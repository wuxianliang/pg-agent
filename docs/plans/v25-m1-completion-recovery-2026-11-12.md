# v25 M1 Complete：恢复与完整收口计划

日期：2026-11-12。状态：完整执行计划；D1–D3已批量裁决，一次有界设计审查已完成并逐项对账。D4–D6遵循已有约束。本计划不解除用户暂停，不授权实施、测试、PG、provider、restore/pack 或 Git 写操作。

## 1. Goal 与范围边界

从已冻结的739源码、B1 UNVERIFIED出发，先修复实际外层入口与依赖封印的两处已证接合问题，将合法 fresh dependency transition 的检查前置到昂贵执行之前，再完成 B1 同候选双 fresh 完整验收。随后按 B2→B3→C1→C2→C3→C4→C5→G 的正式依赖推进，复用已经完成的私有准备材料，完成 Rust 产品链、独立 Python compat、14个主命令、19个当次继承命令及当次 M4 34项验收，最后形成完整 receipt、文档和逐路径提交清单。采用针对当前接缝的改造，不重构冻结 Python oracle，不重做 A1–A4 开工验收，不改变原 M1 行为合同。【推断，依据 E01、E04、E07、E10】

### 1.1 精确终点

只有以下条件全部满足，才可记录 `M1 技术验收 PASS`：

1. B1 两处已证阻断已有新候选实测证据；全部既有控制保留。
2. B1 完成同候选、分别调度的两套 fresh home/target/build/full，并完成协调独立验收；任何旧 partial 不进入新候选的通过集合。
3. B2–C5 全部正式接口已绑定；准备材料中的 UNBOUND 均有对应实现和实际验收证据。
4. single/fair 使用同一执行恢复 spine；104/3168 × seeds 0,1,25 由 Rust 产品实际执行。
5. 六语言完成真实生命周期；Go/Rust/Swift 使用实际 launcher，并产生真实 attestation。
6. owner、IPC、ticket、compat、compile-fail 正负控全部实际执行。
7. 14个主 ID、19个继承命令、当次 M4 34项精确集合全部满足各自退出与证据合同。
8. source/build/contract identity 在同次执行中保持；没有 skip、UNVERIFIED、证据缺口、未批准差异或漂移。
9. `v24/**`、旧向量和六 delta 等冻结面保持；产品缺省继续 Python，未接现有 UI/app/real/session。
10. receipt、Result、README、覆盖矩阵、偏差台账和逐路径清单一致。

技术验收与 Git 动作分开记录。技术验收完成不自动确定当前无 upstream 分支的集成目标；只有技术、文档、清单均完成后，才进入 Git 路由判定点。

### 1.2 本稿的证据与授权语义

- **观察 H**：已取证的历史执行或原工件事实。
- **观察 S**：由所给源码和明确前提推出的静态结论。
- **U**：未解决、未执行或证据不足。
- **推断**：由已列观察支持的工程判断，注明依据。
- 下文“必须”“新增”“执行”均描述未来规格，不表示本轮已经发生。

D1–D3不交给实施者临场选择。Oracle裁决在§3.17记录选择、组合关系、文件范围、理由和证明边界；D4–D6直接执行原计划及用户要求。

---

## Background：本次取证与准备资产

调查依据为`docs/investigations/v25-m1-864a-stalled-acceptance-2026-11-12.md`的IF-0–IF-6及原始工件。三个explore分别核了B1接缝、后续产品接缝、G/历史约定；其具体结论在本节资产表及§2–§3中展开。没有外部研究依赖，不重复已完成的固定API探针。

已证入口0/8、依赖transition静态不兼容、晚期才capture，以及R21 worker RSS主贡献；它们的证据等级与未测739效果见§2.4。旧probe的合法0→125不能标成739实测FAIL。resume提示仅首段是当前暂停状态，历史“最新”段不覆盖本计划§2.1的身份。

原计划§3是组件合同，§6.2仅是工作项摘要/依赖。下面的checkpoint是可复用输入，不是正式release。源码/私有manifest按精确路径rebase；准备义务与当前产品的映射由§3.7逐项登记，不能按描述性数量宣称覆盖。对应公开checkpoint均在`docs/reviews/`下。

| 工作项 | 当前产品接缝 / 准备证据 | 仍须真实实现与验收 |
|---|---|---|
| B2 A2/B1后 | 无line_json.rs/process_io.rs；`v25-m1-b2-source-checkpoint-2026-11-11.md`私有稿未编译；process API probe固定Tokio1.54.1/rustix1.1.5通过能力边界，未声称wait非直属后代 | v1/v2完整wire、stdin不读/双pipe/后代持pipe/signal/退出/无限wait防护、FD/blocked-spawn/owner接口，不能把Done when延期C2形成依赖环 |
| B3 B1/B2/O8后 | backend-launcher main:1仍拒绝骨架；`v25-m1-b3-source-checkpoint-2026-11-11.md`16Rust私有稿、19UNBOUND | 六语言真实生命周期、三native实际launcher/attestation、registry批准来源与变更零spawn、FD/env/guard、全PGNUM |
| C1 A3/B3/O3/O4后 | 无provider.rs/resources；`v25-m1-c1-deadline-implementation-route-2026-11-11.md`选自有绝对期限connector→固定ureq内置RustlsConnector+已登记resolver helper，公开API有源码依据未编译 | history/pricing/TZif及全路径D（含排队/resolver/connect/TLS/HTTP/body/interpret）、helper terminate/join，迟到uncertain，D+J未join整进程非零，gate-fake全覆盖/live-http只编译 |
| C2 A3/A4/B3/C1后 | db.rs:809 HostDb/:1098 RecoveryReport、journal.rs:511 HostJournal、clock.rs:281 Admission、tool_results.rs:177；无dispatch/worker/plugins；`v25-m1-c2-preparation-checkpoint-2026-11-11.md`12Donewhen/798拟case全未实现 | 共享claim/准备/执行/finish/reconcile/recover，20stats、六delta原语义与python_trace_ref四字段canonical域（deltas.py:398） |
| C3 C2后 | 无scheduler；`v25-m1-c3-preparation-checkpoint-2026-11-11.md`3272原pointer/9816seed行、10Donewhen，未执行 | single/fair共享spine，104/3168各seeds0/1/25完整产品执行，busy/cursor/streak/debt/恢复 |
| C4 C2/C3/O4后 | 无supervisor/ipc/ui_control，main拒绝骨架；P0 m1_ipc_schema不是server；`v25-m1-c4-preparation-checkpoint-2026-11-11.md`15Donewhen/1542未实现case | owner唯一、ticket只引用facts、Prepared EOF KnownNotSent与SIGKILL unknown/debt、IPC完整canonical bytes去重、边界/容量、D+J非零退出/两连接实际IDLE |
| C5 C4后 | compat/compile_fail不存在；`v25-m1-c5-preparation-checkpoint-2026-11-11.md`20Donewhen/728描述case/48futurecommands/四能力正负对 | finish只交ticket、raw write本地拒绝、39接口/所有权/compilefail匹配正控与精确E0277/E0599，默认Python不接UI |


G的特殊接缝：现有`commands_m1.json`仍是`product_execution_enabled=false`的P0目标，其中8个build argv与当前A1 `m1_build.py --phase`不匹配；四主测试入口尚不存在。源码核实旧M0 anchors发生在milestone判定前，当前Rust树实际先exit1，而非历史P0 exit2。取证中曾出现“改旧anchors”的建议，已按原合同拒绝；具名M1独立分发见§3.11。历史M1 source目标不覆盖全部当前/未来模块，须按§3.12建立新运行版闭包，不放宽旧exact set。

存储以`docs/reviews/v25-prompt-exports-archive-policy-2026-11-11.md`为准，恢复不是保留历史inode；按§3.15绑定原包与新映射。本次不restore/pack。Git按AGENTS及原计划O5/§6.8处理，只在全部技术工作后仍存在路由歧义时询问一次，见§3.18。

## 2. 当前状态与现有链路

### 2.1 唯一工作区与源码身份

以下是本计划采用的事实底座，不由历史交接中的“最新”段落覆盖。【观察 H，E01】

| 项目 | 已核值 |
|---|---|
| 物理根 | `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d` |
| binding | `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b` |
| branch | `v25/m0-baseline` |
| HEAD | `324ca7396b7f72ce5de8555766162bed618a630f` |
| upstream | 无 |
| Git 观测 | 4 tracked modified / 1390 untracked / 空 index |
| 源文件数 | 739 |
| source aggregate | `8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd` |

上述 Git 状态是既有状态，不清理、不全量 add。原864A/1262C/A5F均 completed；Expired不表示仍运行。用户暂停保持，本稿不恢复任何旧会话。【观察 H，E01、E02】

### 2.2 阶段状态矩阵

| 阶段 | 当前有效状态 | 恢复后的责任 |
|---|---|---|
| P0 | 历史已裁事项保留 | 不重开 O1–O8、PGNUM、anchor-recovery、v5-count |
| A1 | PASS | 引用历史验收；后续候选仍执行必要构建与依赖检查 |
| A2 | PASS | B1及最终产品执行全部适用 codec 回归 |
| A3 | PASS | B1及最终产品执行全部适用 journal 回归 |
| A4 | PASS | B1及最终产品执行全部适用 DB/clock/PGNUM 回归 |
| B1 | UNVERIFIED | 入口、transition、seal 接合及双 fresh 完整验收 |
| B2 | 私有准备终态；正式 UNBOUND | wire/process 产品实现与独立生命周期验收 |
| B3 | 私有准备终态；正式 UNBOUND | registry/launcher/六语言真实链 |
| C1 | 私有准备终态；正式 UNBOUND | provider/history/pricing/deadline 实现 |
| C2 | 私有准备终态；正式 UNBOUND | 12项 Done when、共享 spine |
| C3 | 私有准备终态；正式 UNBOUND | 10项 Done when、两调度器 |
| C4 | 私有准备终态；正式 UNBOUND | 15项 Done when、owner/IPC/ticket |
| C5 | 私有准备终态；正式 UNBOUND | 20项 Done when、compat/capabilities |
| G | 私有准备终态；正式 UNBOUND | 独立 M1 分发、完整 runner 与收口 |
| M1 | INCOMPLETE | 仅整体验收完成后改变 |

“历史 PASS 不重做开工”不免除当前候选必须执行的适用回归，也不允许把历史阶段 PASS 当作新候选的产品执行结果。【推断，依据 E01、E07、E10】

### 2.3 Harness 层的现有职责与 mutation point

当前 B1 调用链：

```text
outer Guardian
  → admitted worker
  → B1Build：fresh cache/source/target 与 compile_candidate
  → run_formal_candidate
  → phase_facts.begin
  → case/native/mutant
  → execute_prior：真实 prior
  → evaluate_phase(A2/A3)
  → A4 唯一 PG owner 执行
  → evaluate_phase(A4)
  → resolution / obligation assessment
  → outer terminal 与协调独立验收
```

其中：

- `DependencySources` 拥有依赖 archive manifest 和 `markers_seen`，`verify()` 真实核验依赖树并推进已见 marker 集合。
- `B1Build` 拥有命令序列、复制输入、driver/binary 身份和本批构建状态。
- `Guardian` 拥有准入进程组、worker birth identity、heartbeat、资源采样与外层清理责任。
- inner owner 只拥有一次命令及其进程组。
- `phase_facts` 的 `_SESSIONS` 是进程内、绑定 builder 的会话状态；seal 只能来自本进程原 evaluator，历史 receipt 不能产生新 seal。
- PostgreSQL、journal、产品 owner 的业务 mutation 尚不能由 B1 component evidence 宣告完整实现。

这些职责已有可复用实现，应在其边界内扩展，不另建通用执行框架。【观察 S，E03、E04、E05、E06】

### 2.4 已证阻断与未证项

| 编号 | 等级 | 已确认内容 | 对恢复顺序的约束 |
|---|---|---|---|
| B1-I | H | 私有 controller 在 bootstrap 前 import `v25`；实际 script 入口 exit1、0/8 child | 先核实际 controller argv，不能只核 worker |
| B1-D | H+S | 全部 commands 的 dependency before/after 全等误拒合法 `.cargo-ok` 增长 | 恢复原状态转换语义；源修产生新候选 |
| B1-L | S | 真实 prior 先于首次 capture；错误会晚暴露 | 廉价 seam 检查必须先于昂贵段 |
| B1-C | H+S | 八控制全未执行，且不覆盖 dependency seal seam | 八控制和新增 seam 控制分开记录 |
| B1-R | H/U | R21 owned_rss 超限且 cleanup UNKNOWN；739改造效果未知 | 保留原失败；新候选必须重新测量 |
| B1-A3 | S/U | 成功 reader journal 的 ctime 已有窄例外；未证明整体 seal 成功 | 保留例外，禁止扩大成泛化 metadata 忽略 |
| B1-A4 | U | 完整 producer/readset 契约未核准 | 单列正式前置工作，不预设必过或必败 |
| B1-X | U | xattr 16MiB 与元数据行1MiB条件性预算接合未证 | 核实际输入及边界，不能写成已发生缺陷 |
| G-R | H+S | M1 在旧 M0 preflight 前被 Rust 禁止检查拦截，实际先 exit1 | M1 必须在旧 M0 preflight 前分流 |
| G-S | S | `source_identity()` 硬编码 M0 format；历史 M1 manifest 不覆盖实际闭包 | 使用显式受控格式和新运行版身份 |

依据分别见 E02–E09。旧 `probe-metadata` 的0→125 markers是旧候选合法 transition 见证，不是739候选的新 FAIL；到达该比较之前还可能被其他门阻断。【观察 H+S，E03、E04】

---

## 3. 详细设计与执行合同

### 3.1 非目标与不可改项

| 冻结面 | 本计划的限制 | 可证伪检查 |
|---|---|---|
| `v24/**`、SQL、权限、loader、M4 CHECKS | 零修改 | 相对 B-M4 diff/status；CHECKS 精确集合 |
| Python 六项缺陷 | 保留 oracle 原行为 | 六 delta 原始 hash、原比较器与负控 |
| `v25/vectors/v5/**` | 30 payload业务审计＋index完整性，共31物理文件 | 原 size/SHA/HEAD/generator 绑定 |
| 原 M0 manifests、probe lock | 不覆盖、不改 validator 语义 | 原字节保全 |
| P0/pre-A1 anchors | 不放宽 Rust 禁止、不自动 fallback | 原入口正负控仍得到原分类 |
| 原739及全部旧失败证据 | 不回填、不改 metadata、不拼接 PASS | 原 manifest/receipt/hash 保持 |
| 产品组合根 | 不接 UI/app/real/session；缺省 Python | 导入及构造可达性检查 |
| M2/M3 | 不实施 shadow、S/R、四格崩溃矩阵或接管 | receipt 明确未授予 |
| transport | gate-fake缺省；live-http仅编译 | 互斥 feature 正负控与零真实发送 |
| 数据库 | 恰两条产品连接；无新 SQL/RPC | LOGIN、固定模板、连接计数及 IDLE 见证 |
| 执行后端 | 不新增 DuckDB/PG backend、Cordis、proxy、daemon | crate/operation/registry 闭集检查 |

冻结规范包括2026-11-08原计划及其具名日期化修订；动态 Result、README、矩阵和台账不反向修改规范。【观察，E07、E10、E20】

### 3.2 Approach 与替代方案理由

采用三个连续层次：

1. **恢复 B1 可信执行入口与契约接合。** 先解决能由小见证证伪的问题，再执行八控制和完整 full。
2. **逐阶段正式化 Rust 产品链。** 私有稿只提供源码、输入和义务映射；每阶段重新绑定当前正式接口、候选和证据。
3. **原子启用完整 M1 gate。** 新 manifests、validator、runner、completeness、build identity 同步启用，不能出现空集合也能 complete 的中间状态。

这是针对现有架构的改造：保留 `DependencySources.verify()`、finite process owner、Guardian、原 evaluator、原比较器、PrivateFixture、network guard、oracle 和原继承命令；新增 Rust 模块沿原依赖方向组合。【推断，依据 E03–E10】

以下替代不成立：

- **改旧 anchors 允许 Rust**会改变历史 M0/pre-A1 语义。应新增 M1 路径，在旧 preflight 之前分流。
- **抬 RSS 或减少 cases**会改变验收条件，不能证明原条件下完成。
- **把 worker 工作搬到未合计进程**会逃离原 owned RSS 口径；允许的执行任务仍须归入真实所有者。
- **只补 controller 导入路径**不能解除独立存在的 marker 契约问题。
- **八控制通过后直接宣告 seal 成功**没有覆盖依据；它们不调用该 seam。
- **重写全部私有准备材料**不能自动提高产品正确性。若 D4 选择重写，只重写需要替换的产品源码，原输入、义务和负控映射继续复用。
- **提前编造最终 runner receipt**会掩盖尚未实现的 executor。所有缺失必须保持 incomplete。

### 3.3 B1：outer、admit、dependency seal 与 suite

#### 3.3.1 入口和准入

未来 controller 与 worker 的启动合同：

- 显式传入上述物理 worktree 根。
- bootstrap 仅使用 stdlib；在首次项目 import 前验证根、入口文件 size/SHA，并把该根放入搜索路径。
- Python 可执行文件仍使用批准的真实解释器；其所在 venv 不参与源码根推导。
- 私有 controller/worker 使用明确的 `-c` bootstrap，在独立 globals 中执行已绑定 payload；私有脚本不注册成带私有 `__file__` 的项目模块。
- 每层记录完整实际 argv、cwd、清洗后的有效 environment、payload hash、解释器身份和导入来源。
- `m1_b1_admit.py` 继续 stdlib-only、pre-exec handshake；下一解释器需要的 flags 必须出现在下一层 argv，不能依赖继承。
- 正式 outer 的模块启动也采用相同根绑定规则；不更改其进程所有权或 admission 规则。

入口正控必须证明项目模块来自本物理 worktree；负控覆盖错误根、错误 payload SHA、缺失根、错误参数排列和 script/`-c`层次混用。负控父测试期望捕获稳定拒绝；拒绝后零业务 child。【推断，依据 E02、E06】

新session→PID/PGID/birth记录→原子发布request→Guardian验真并登记group→ACK→admit execve，顺序保持。ACK超时或身份冲突禁止业务执行；spawn后的所有fallible操作均受有限cleanup覆盖。原controller exit1、空stdout、360-byte stderr及0/8事实保留。

`Guardian.groups`、birth identity、request/ack hardlink 和 ledger 的所有权保持。未知逃逸后代 exhaustion 仍不在现有证明范围内；不能把 `ps` 观察升级成任意 fork/setsid 的完全保证。【观察 S，E05】

#### 3.3.2 dependency transition 的共同语义

无论 D1 选择哪种落点，下列谓词相同：

| 字段/对象 | 必须验证 |
|---|---|
| snapshot 外形 | 闭字段、精确类型；bool不能冒充整数 |
| `archive_manifest_sha256` | 等于当前 checksum-approved archive manifests 的摘要 |
| `packages` | 等于 manifest 的实际 package 数；当前冻结集合为125 |
| `files` | 等于 manifest 的实际文件数；当前冻结集合为7997 |
| `cargo_markers` | 排序、唯一、每个名称属于实际 package 集合 |
| 单命令 before→after | 不变字段保持；before markers ⊆ after markers |
| 真实依赖树 | 继续由原 `DependencySources.verify()` 核路径、目录、普通文件 bytes 和 marker 精确 `b'{"v":1}'` |
| 跨次观察 | 不得撤销原 verifier 已见 marker；不引入相邻 snapshot 全等要求 |

摘要不能替代真实树核验。不得预置正式 home 的 marker、按 command label 豁免、删除编译命令前缀或更改原 `verify()`。【规格，依据 E03】

新增正负控至少覆盖：

1. 相等 snapshot。
2. 原真实0→125合法 transition。
3. 部分集合合法增长。
4. marker 删除或跨观察回退。
5. marker bytes错误。
6. 未批准 package 的 marker、重复名称、错误类型或额外字段。
7. 普通源码文件变更、目录集合变化。
8. package/file/manifest 摘要不一致。
9. receipt 声称合法但真实树不符。
10. intent、final row 与 builder 内存 row 不一致。

历史 receipt 只作为回归输入；fixture 只证明验证逻辑，不制造新候选 seal。

两个旧 consumer 位于 `v25/harness/m1_b1_suite.py:200`、`v25/harness/m1_b1_resolutions.py:72` 的实际引用 label、调用顺序和 marker 状态必须逐项核准。按D1裁决，新consumer共享helper；旧consumer默认保持原全等，逐调用点核准后才作必要接入，不新增跨行产品规则。【观察 U；推断依据 E03、E04】

#### 3.3.3 前置 seam 检查

昂贵 case/native/prior 之前必须完成：

- 实际入口 smoke。
- dependency transition 正负控。
- 对本批真实 compile prefix 的准入记录、intent/final、依赖转换和 terminal 证据核准。
- command label唯一性及前缀顺序绑定。

按§3.17 D2裁决：早晚调用同一validator，真实compile prefix在每次full内早核；窄控制先证明调度接合。晚期仍覆盖完整284命令，seal的`command_digests`覆盖完整序列。前置检查失败立即停止，不能先跑prior再解释失败。【推断，依据 E04】

#### 3.3.4 phase facts 与 A3/A4 producer 核准

保留：

- WeakKeyDictionary 会话、PID/birth/candidate/root/guardian 绑定。
- 原 evaluator identity、真实 live return、事实计算 body。
- base/readset、全部 command evidence、Guardian freshness 和最终 outer terminal 的分层。
- A3仅成功 reader journal 允许明确的 ctime transition；其余 stat、bytes、xattrs不放宽。
- A4唯一 runtime、先 runtime admission 后 helper、实际 driver身份、真实 SQL hash域、正常删除与故意保留的不同 runtime。

新增一份 producer→consumer 对照表，逐字段登记：

`producer函数 / 实际路径 / 写入时点 / schema / hash输入域 / 正常mutation / consumer / 失败分类`。

核准对象必须覆盖 `_FIXED`、`_TREES`、`_base_files()`、`_command_files()`、`_journal_paths()`、`_fixture_inputs()` 和晚期 seal consumer。特别检查A4预存输出拒绝时点、bootstrap保留、runtime/helper/driver三个token、`.partial`与published的合法hardlink、权限产物、SQL各hash输入域与同次raw/语义视图/实际reader I、真实return、worker/parent birth及正常删除后terminal状态。故意retained的runtime与正常runtime分离，沿原ownership helper识别，禁止广扫`/tmp`；27detector和229责任逐项核原来源。【推断，依据 E04、E08】

对 xattr/行预算，先确定当前 readset 最大实际行与生产上限。不得直接新增拒绝合法 metadata 的上限；若完整合法 metadata 无法由现有行格式承载，必须先形成具名 schema/reader/writer 同步方案，再冻结新候选。当前触发状态保持U。

#### 3.3.5 suite 生命周期

保持原业务命令的 statement 顺序、原比较器和事实计算 body。当前 `_run_case_phase()` 的词法返回继续释放 cases/by_case；进入 prior 时不通过闭包、异常 traceback或返回值保留展开请求。

内存方面：

- `_same_readset()` 可改为显式栈逐字段比较，只有准确枚举的 journal `st_ctime_ns`允许变化；不再为归一化同时 deepcopy两套 readset。
- 测试必须证明新比较与原比较对全部允许/禁止变化给出相同结论。
- 不在本轮恢复中引入未经证明的通用流式 EvidenceStore或新的秘密扫描语义。
- 对 `b''.join`、全量 A2最后一次 compare、晚期 catalog重载等仍存在的成本单独观测；不声称上述局部改动足以解决峰值。
- 若 full仍超限，保留失败和当前观测，停止依赖放行；下一次补丁必须明确指向实测持有对象，并重新冻结、重新完成同候选验收。
- 保留原uncached facts body、pinned ORDER matrix和原业务命令顺序；删除重复evaluator、变更writer/seal schema不属于自动获准的优化，须单列等价性与新候选重验。

B1集合保持：284命令、6634请求、607义务、6679断言、30golden、三mutants、六overlay；A2 224813、A3 762+3locks、A4 PGNUM24672+27detector及229责任完整回归。唯一 RESOURCE004继续保留原诊断角色，不能以 Rust成功替代 Python资源结果。【观察，E01、E04、E11】

### 3.4 B2：`line_json` 与有限 `process_io`

B2正式实现等待 B1 release。现有私有稿未编译，process API probe仅证明已记录的能力边界，不是完整生命周期验收。【观察，E12】

#### 接口与所有权

新增 Rust模块：

- `line_json.rs`：纯解析/编码/分类模块，不持进程、DB或journal。
- `process_io.rs`：一次执行对象，独占 child handle、stdin/stdout/stderr、PGID、绝对deadline、计数器及cleanup结果。

接口形状：

```text
parse_v1(raw stdout, exit status, operation) → legacy response classification
parse_v2(raw stdout, exit status, operation) → strict response classification
async run_process(owned validated input, deadline, inherited-fd policy)
    → Result<raw process facts, typed execution/infrastructure error>
```

执行输入只包含已验证argv/cwd/env/operation/stdin/限额/fd策略，不接收effect、claim、DB、journal或可变registry。原始process facts保留stdout/stderr bytes、exit/signal、deadline/限额原因、直接child身份/reap及group/pipe终态、cleanup错误，供上层按实际发送事实分类。异步、可失败接口必须并发推进stdin/stdout/stderr与child状态，不能在owner线程串行阻塞等待。

内部失败必须区分四类：spawn前确定未执行、spawn后不确定、监视能力缺失、清理失败。这是内部分类描述，不新造稳定reason标识符或wire/domain outcome；保持原阶段/reason：spawn前确定未执行须有零spawn证据；spawn后不确定不得重放或降成KnownNotSent；必需监控能力在spawn前缺失为UNVERIFIED/exit2且零业务IO，运行后失监为基础设施FAIL/exit1并保留uncertain事实、停止新IO；cleanup失败保留实际错误并有限TERM/KILL/reap/group/EOF核验，不能降级普通工具结果。预期负控由父测试核准确类别和后置，不接受任意非零。

#### 数据流与算法

1. 验证 stdin与timeout。
2. 建立新的受管进程组，登记实际spawn及直接child身份。
3. 并发推进 stdin写入、stdout/stderr读取和child状态。
4. 每轮使用同一剩余deadline；partial/Interrupted/WouldBlock不能重置期限。
5. stdin完成后关闭写端。
6. 成功必须同时具备直接child退出、直接child reap和两路真实EOF。
7. 超时、超限、取消或监控失败进入有限TERM/KILL、drain和reap。
8. cleanup未能证明完成时返回基础设施失败，不能分类成普通工具成功/失败。

限额：stdin≤1MiB、stdout≤65,536 bytes、stderr≤16,384 bytes；timeout默认5,000ms，范围 `(0,300000]`。v2 invoke再受descriptor和registry cap限制。deadline覆盖spawn、stdin、输出、退出和后代持pipe。

v1保留原splitlines及历史接受域。v2恰一帧、末尾LF、严格UTF-8/J；invoke必须有tool，其他operation禁止tool。仅exit0＋合法success为success，exit3＋合法error为known failure，其余归unknown。

B2必须独立证明：stdin不读、双pipe压力、关闭输出但不退出、leader退出后后代持pipe、signal、异常退出、spawn失败、取消与超限均有限结束。不能把cleanup、FD安全或blocked-spawn延期给C2；后续owner只调用已验收接口。

### 3.5 B3：`ApprovedRegistry`、launcher与六语言

现有 launcher仍为拒绝骨架；私有B3稿中的driver也是拒绝骨架，19项UNBOUND必须逐项销账。【观察，E13】

#### registry

`ApprovedRegistry`持有不可变revision、snapshot来源bytes/digest、五字段索引及已验证执行配置。

```text
replace_registry(expected_revision, snapshot, snapshot_digest)
    → 新revision 或稳定拒绝
resolve_binding(pin, install, tool) → immutable ToolBinding 或原阶段/reason
preflight(binding) → owned ProcessInput 或 KnownNotSent
```

替换先完整验证，再一次发布；任一条失败保留旧revision。busy时拒绝替换。dispatch捕获不可变批准输入，执行中不重新查可变registry。

批准来源A来自匹配pin前独立冻结的bootstrap/replace_registry snapshot；P来自当前raw pin，禁止P→A。相同五字段key不得绑定不同执行配置；保留原拒绝reason/SQLSTATE，不因新codec正确而放行旧拒绝。PGNUM保留A/D/H/N/P/I来源与全字节关系、原五字段身份及原拒绝阶段/reason，不以JSONB数值相等或双摘要替代。【规格，依据 E07、E13】

#### launcher与最终预检

- python/javascript/typescript：绝对runtime＋绝对artifact，恰两项argv。
- go/rust/swift：绝对launcher＋绝对native artifact，恰两项argv。
- artifact digest覆盖`argv[1]`；runtime digest覆盖interpreter或launcher。
- pump在spawn前完成路径、containment、regular file、digest、owner-exec、setuid/setgid及环境/fd检查。
- launcher只做最小execve，不解释工具参数、不接registry领域类型。
- runtime/artifact在批准后、最终预检前变化：launcher/backend spawn均为零。
- 不宣称任意并发替换下的原子hash-exec保证。

环境allowlist后再次剥离provider key、PG*、DSN和已知秘密值；backend不得继承PG/bootstrap/host IPC fd。资源、工具和inspect路径使用同一B2有限执行机制。

验收必须覆盖每语言prepare/invoke/inspect/release、孤立artifact目录、无运行时编译下载、三native真实launcher、真实guard与attestation。attestation逐字段绑定真实source/build/runtime/artifact/argv/toolchain/guard identity、唯一artifact和依赖清单，核schema与实际执行事实一致；`planned_M1`是失败，不是兼容分支。

### 3.6 C1：provider、history、pricing与绝对deadline

现有已选路线保持：自有绝对期限TCP Connector→固定ureq内置RustlsConnector→外层期限guard，并登记系统resolver helper。公开API有源码依据，尚未证明可编译或满足总期限。【观察，E14】

#### 类型与执行边界

`provider.rs`内保持三个责任边界：

```text
build(effect, journal history, pins) → PreparedCall 或已知pre-send failure
send(owned PreparedCall, absolute deadline D, original ticket/driver epoch,
     registered task/helper ownership) → TransportFacts
interpret(PreparedCall, TransportFacts) → domain outcome
```

- `PreparedCall`拥有body、tool maps、messages、reserve/max tokens、estimate与timeout。
- `TransportFacts`保存原HTTP status、原/部分response bytes、metadata、wall_ms、发送不确定性与任务终止信息。
- owner持有原claim、journal和解释资格；执行线程只持拥有型输入与completion发送端。

#### D与J

D在execute admission由owner生成，包含排队、resolver、逐地址connect、TLS、HTTP write/read、body缓冲及解释前后检查；线程启动时不得重置。J固定5s，仅用于终止/join。

所有底层partial/Interrupted/WouldBlock循环及两层`maybe_await_input`缓存分支检查同一D；剩余预算非正立即禁止新IO，禁止正数timeout floor/`not_zero`或重置完整timeout。TLS内部吞错不能清除共享expiry/error latch。每次独立Agent，保留原hostname/SNI/证书验证，不增加默认connector/resolver、proxy、redirect fallback或未批准依赖。

resolver helper必须先登记真实handle/身份，再解析。主任务completion、主任务终止、所有helper终止、全部join是不同事实。

- D到达且未完成：owner进入Stopping，不再admit。
- 迟到结果保留facts并按uncertain处理，不能变成及时成功或未发送；仅关联原ticket/driver epoch，终态后不改outcome/history、不二次settle，不由新epoch接管旧资格。
- 有completion但helper仍未join：不能释放资格。
- D+J仍无法确认全部终止/join：独立推进的owner/watchdog执行`join_timeout`非零整进程退出，不提前finished/settle，不主动解锁。
- Fake必须经同一guard/状态机，逐项覆盖：零预算；多地址耗尽；partial IO；Interrupted/WouldBlock；TLS吞错后的latch；两层缓存；迟到body/decode；shutdown失败；helper/clone残留；本地Fake子进程delayed/no completion、EOF、旧ticket/epoch及join-timeout。每例核实际任务/helper终止、join、资格/锁与债务，不只核返回值。Fake不证明真实网络期限实测。live-http仅编译/配置检查，不解析真实provider域名，不发送请求。

#### history与pricing

history仅从原journal构造seed、steer/respond、assistant原content/reasoning、原tool-call ID及parent ordinal对应结果；验收比较下一次请求bytes。tool名称、三映射、pin顺序和duplicate/collision reason保持；claim lease与admission required分开：model有adapter时申请`min((ceil(timeout_s)+60)*1000,300000)`ms，其他kind或无adapter为原`default_lease_ms=30000`；timeout拒绝bool/非数/原范围外值，fractional和cap边界实测，不能用admission required替代申请公式。

pricing采用已裁bigdecimal兼容层：precision28/HalfEven，最终1e-12 quantize/ROUND_HALF_UP；count仅接受非负精确整数，bool不得冒充；保留负零、InvalidOperation和无价格条件。嵌入与oracle同源的Asia/Shanghai TZif及来源/版本/SHA/许可；覆盖全部transition±1秒、1986–1991夏令时、峰谷端点和异常。不得使用固定+08或宿主可变文件降级。

### 3.7 C2：`dispatch`、`worker`、`plugins`共享spine

现有`HostDb`、`HostJournal`、`Admission`、工具结果模块作为基础复用；dispatch/worker/plugins尚未实现。准备稿12项Done when、798拟case均不能视为执行结果。【观察，E15】

#### 类型与能力

- `OwnerCore`：唯一拥有两连接、journal、registry revision、调度状态、epoch和在飞槽。
- `Pump<S>`：sealed typestate；仅Idle具备model/tool admission。
- `ModelPermit`：私有构造、不可Clone/Copy、不可序列化。
- `PendingDispatch`：owner context与一次性拥有型execution input分离。
- `DispatchOutcome`闭集：`Responded(facts)`、`KnownNotSent(reason)`、`SendUncertain(reason, available_facts)`，均含wall_ms。
- `RoundStats`精确保留20字段：

`rounds`、`claimed`、`executed`、`settled`、`reconciled`、`recovered`、`skipped`、`idle`、`last_reply`、`scope_visits`、`new_opportunities`、`claim_conflicts`、`prepared_attempts`、`orphan_blocked`、`recovery_commands`、`recovery_applied`、`recovery_has_more`、`manual_debt_ids`、`pending_work`、`stop_reason`。

`progress=claimed+executed+settled+reconciled+recovered`；fair推进另看实际动作，空recover不能制造进展。

#### 共用接口与顺序

```text
claim_and_reread → prepare_effect → execute_captured
    → finish_original / reconcile_original
validate_recovery → stats与债务更新
```

所有DB调用为短事务，正常domain envelope也COMMIT，驱动异常尝试ROLLBACK；协议状态不明停止owner。journal及外部IO前两连接须有真实IDLE证明。

六修复保持：

- D-LEASE：DB时间＋monotonic下界；`R_receive=max(0,lease_until-server_time-full_RPC_RTT)`，`R_dispatch=max(0,R_receive-monotonic_elapsed_since_receive)`；prepare的lease样本与下界绑定effect、原journal token及ticket/driver epoch，replacement token或新epoch不得继承旧执行资格。resume严格`>`，prepare/lease_ok使用`>=`；worker内联`required=int(timeout_s*1000)+5000`，独立`lease_requirement_ms=ceil(timeout_s*1000)+5000`；非model resume原required=0，spawn前另执行D-TOOLLEASE，不改resume算子。
- D-RECOVER：确认命令数与applied动作数分开；不增加settled；malformed/重复effect停止。
- D-TOKEN：原journal token是旧outcome唯一token；replacement token零旧outcome RPC、零重发。
- D-NOIO：started前已知不执行，先durable finished含`no_io:true`再settle；不造history。
- D-ERROR：build前已知未发送为failure；发送可能发生后的坏返回、interpret异常或执行panic为unknown；owner invariant/DB/journal失败不能降级成普通工具failure。
- D-TOOLLEASE：完整预检后、spawn紧前新检查，`remaining>=timeout_ms+5000`；required−1/等于/+1全部测。

#### C2执行索引（12项准备责任的落地核对）

| ID | 可证伪条件 |
|---|---|
| C2-01 | claim lease公式、原token重读及固定DB路由完整 |
| C2-02 | prepare捕获输入、批准和lease样本；无隐含第二资格 |
| C2-03 | execution input不含owner/DB/journal/可变registry |
| C2-04 | model/tool/resource共用正式执行接口 |
| C2-05 | no-I/O durable顺序与history边界正确 |
| C2-06 | 原facts由owner解释，原token finish/settle |
| C2-07 | reconcile涵盖同/异终态及token替换 |
| C2-08 | RecoveryReport全字段、重复及错误严格验证 |
| C2-09 | 三journal恢复查询保持原排除集和首现顺序 |
| C2-10 | RoundStats20字段及merge/progress精确 |
| C2-11 | 六delta原始四字段canonical引用域与目标行为完整 |
| C2-12 | 故障、取消、存储失败后停止新IO并保留债务；当前候选全回归 |

本节编号是本计划的执行索引，不冒充原checkpoint的逐字编号。实施前必须机械展开原计划§6.2、对应checkpoint及私有manifest中全部Done when，逐项映射本索引；不一致保留UNBOUND并补足，不以本表替换原义务。C3/C4/C5同样执行该规则。

### 3.8 C3：纯scheduler与single/fair

scheduler不拥有DB、journal、spawn或HTTP能力；输入为观察与上次动作结果，输出为下一步intent。selected effect、未来响应和最终stats不能提前成为输入。

single按reconcile→resume→orphan→expiry/recover→discovery。fair完整分页、RR、cursor/streak、burst=3、prepared/recover(16)/fresh配额；一次调用每effect至多一次物理claim。作用域和effect去重集合只在规定生命周期内有效，不能把失败claim偷偷重试。

C3的10项完成条件：

1. 输入、visit/action intent和状态转换与冻结3272原pointer逐项对应。
2. single顺序及空/未知/过期输入正确。
3. fair完整分页，包括空尾和重复effect处理。
4. RR、cursor及输入顺序行为正确。
5. streak与burst=3边界正确。
6. prepared/recover(16)/fresh配额正确。
7. 每effect每调用至多一次物理claim。
8. 空recover、manual-only、blocked及债务核销不制造虚假推进。
9. 20字段stats、merge、pending_work及stop_reason正确。
10. 104/3168 × seeds 0,1,25全部经产品spine实际运行，9816 seed行逐输入、expected和原行hash绑定。

准备映射和oracle只能给expected，不能替代第10项。【观察/推断，依据 E16】

### 3.9 C4：supervisor、IPC、UiControl与ticket

#### owner与ticket

owner使用Tokio current-thread；PG driver在同runtime推进；阻塞HTTP在受管线程执行。业务mutation始终由唯一owner串行处理。

内部状态：

| 状态 | 持有事实与允许行为 |
|---|---|
| Idle | 可admit、recover、replace_registry |
| Prepared | 持原context、execution input、已durable started；execute尚未准入 |
| Running | 原资格已消费一次，等待原任务 |
| Completed | 原facts已保存；尚未interpret/finished/settle |
| Finished | 缓存首份stats，重复finish零IO |
| Stopping/Poisoned | 禁止新admission，仅有限收尾 |

ticket引用绑定effect/task/epoch/原token；真正资格和facts留在owner表。IPC/Python不能提交outcome。

- `execute_ticket`重复关联原执行。
- `finish Prepared`返回`ticket_not_executed`，不能隐式发送。
- `finish Running`等待原任务。
- `finish Completed`由owner interpret→durable finished→原token settle/reconcile→缓存stats→释放槽。
- 跨epoch、未知或异绑定ticket零IO拒绝。
- 通道存活但未finish维持busy，不自动过期或settle。

Prepared EOF先停止admission；仅owner证明execute从未准入时写普通KnownNotSent failure finished，省略`no_io`，再原token对账。execute与EOF由同owner排序。SIGKILL丢失内存证明，started无finished按unknown/debt恢复，不补发。Running/Completed收尾使用C1原D和facts；D+J未join按整进程非零退出。【规格，依据 E07、E17】

#### IPC与容量

- 4-byte unsigned big-endian长度，UTF-8 JSON，最大16MiB；stdout仅协议帧。
- bootstrap单独inherited pipe一次读取，关闭后不能二读；DSN/key不进入argv、普通IPC、日志、journal、receipt或backend env。
- 固定32 operations：registry `replace_registry`；worker `run_once/run_until_idle/run_scopes_until_idle/prepare/finish/lease_ok`；ticket `execute_ticket/ticket_status`；原九个具名host reader；`command_recover`；UI `scope_control/install/fiber_control/dispose/start/cancel/steer/respond/poll/wait_check`；observation/lifecycle `journal_snapshot/status/shutdown`。九reader的精确名称及参数从冻结schema机械展开登记，不自行发明。
- 不接受SQL、任意argv、任意文件读取或Python outcome。
- request_id为1–128个0x21–0x7e字符。host IPC按字段schema验证，不能整体套严格J的safe-integer/no-float限制；宽整数保持精度。非法UTF-8、重复键、非法常量、非有限float、孤立代理和非法envelope/schema在admission前关通道，不登记/缓存。
- 完整四字段请求`v/request_id/operation/args`在补默认前做Python canonical全字节身份；SHA仅索引。
- 所有admitted请求保留身份和首份响应（含首份错误），无LRU。省略/显式默认、1/1.0及正负0.0按canonical原字节区分，不先补默认或数值归一化。
- 4096条/64MiB；执行前预留`|C|+16MiB+4`，完成改计实际C与首响应帧。
- 同ID异内容关通道；同内容关联原任务或首响应。
- 触限请求不登记、不执行，返回稳定capacity错误后有限关闭。
- snapshot绑定上界seq分页；单条超帧报错，不截断。容量不足的稳定reason为`cache_capacity`，不登记触限请求、不执行操作后有限关闭。
- 出管道背压停止读入；写失败按同一有限shutdown处理。

正常shutdown顺序是：停admission→按Prepared证明/Running原D/Completed原facts收尾→确认全部执行任务与helper终止并join→完成允许的durable finished及原token对账→关闭两连接及driver→最后关闭journal/释放flock，并完成IPC/child有限清理。D+J未join或DB/journal/invariant失败不得走假clean路径，保留原事实/债务及非零终态；正常顺序不能使watchdog被阻塞join占住。

UiControl借用同一control连接，十verb机械绑定冻结十二生产模板；保留expected generation/control_seq和command key，不自动更新后重试。install必须传原canonical manifest bytes及artifact SHA原bytes；IPC bytea采用冻结schema约束的十六进制表示，解码后绑定SQL参数，不将JSON对象或重编码manifest冒充原批准bytes。

#### C4执行索引（15项准备责任的落地核对）

1. 唯一owner/current-thread与两连接。
2. sealed idle/busy能力边界。
3. 单在飞槽及busy admission规则。
4. prepare内started durable与IDLE边界。
5. execute至多一次。
6. Completed只存facts，不提前settle。
7. finish及重复finish。
8. Prepared EOF/KnownNotSent。
9. EOF/execute竞争及SIGKILL unknown/debt。
10. D、J、迟到消息、helper join与非零退出。
11. framing/UTF-8/重复键/常量/宽数值边界。
12. canonical全字节去重。
13. 条数、bytes、预留、分页和背压容量边界。
14. UiControl十二模板、十verb、秘密与FD隔离。
15. shutdown关闭顺序、实际IDLE、flock与进程清理。

1542描述性case必须绑定真实executor后才可计执行覆盖。【观察，E17】

### 3.10 C5：compat与compile-fail

compat独立构造，不接现有AgentRuntime。一个reader分发响应，写锁保护帧；reader线程不执行业务。调用方finally必须finish或关闭通道触发owner收尾。

接口保持原外形：

```text
run_once(scope) → RoundStats
run_until_idle(scope, max_rounds=16) → RoundStats
run_scopes_until_idle(scope_ids=None, max_rounds=16) → RoundStats
prepare(scope, *, allow_dispatch=True, fair=False, offload_kinds=None)
finish(prepared, result) → RoundStats
lease_ok(effect_id, token, timeout_s) → bool
```

`PendingDispatch.call`只调用execute_ticket并返回绑定handle；`finish`验证handle，仅发送ticket引用。`RustHostDB.claim/settle`在本地固定抛`HostContractError(raw_write_unavailable)`，零IPC。journal/registry只读view。

C5的20项完成条件：

1. 独立client启动与显式bootstrap。
2. bootstrap秘密与fd一次性生命周期。
3. 单reader响应分发。
4. 写锁与断连唤醒所有等待者。
5. 三个run接口及默认值。
6. prepare全部关键字外形。
7. PendingDispatch callable只执行ticket。
8. completion handle绑定ticket/epoch。
9. finish只交ticket。
10. 错配/未知handle本地拒绝。
11. caller finally/关闭通道收尾。
12. 九reader参数顺序与默认值。
13. command_recover/UI门面与原key行为。
14. claim本地固定拒绝。
15. settle本地固定拒绝。
16. journal只读方法及分页上界。
17. registry只读与受控snapshot生产。
18. 稳定错误映射、20字段stats和集合排序。
19. 四对能力正负编译控及feature互斥控。
20. 39接口/13所有权/728描述性case/48未来命令全部绑定当前候选；确认无产品组合根接线。

compile-fail正控先用相同imports/types/deps/compiler/edition成功；负控必须命中特定E0277/E0599或明确feature诊断，缺包、语法错和链接失败不能算通过。【观察/规格，依据 E18】

### 3.11 G：独立M1分发、runner与保全

当前`run_checks()`在判断milestone前调用M0 anchors，含Rust树先exit1；`m1_anchors`的m1 phase仍明确未启用。【观察 S，E09】

G必须：

1. 在旧M0 preflight之前完成milestone分流。
2. 保留M0参数、validator、27项精确集合和anchors行为。
3. M1进入独立runner，显式使用运行版manifest与具名M1 anchor闭包。
4. 新M1 anchor路径验证两个crate、实际source manifest、历史M4证据及v24冻结面；不调用pre-A1路径假装完成M1验证。
5. 原`m1_anchors`的pre-a1限制保持；启用m1使用新profile，不覆盖旧profile。
6. `--only-m1`任何子集即使所有选中项成功也incomplete/exit2。
7. `--only Wn`只适用于M0；跨milestone参数组合在创建执行资源前拒绝。合法部分选择仍exit2；真实FAIL优先exit1。M2/M3保持未实现，不以删除`milestone_not_implemented`冒充实现。
8. 所有command rows为Python front-end，避免把Cargo命令错误加上`sys.executable`。
9. 原A1 `m1_build.py --phase`继续有效；正式M1新增专用`m1_build_runtime.py --command-id`，不让P0旧argv伪装成可执行接口。

精确主序列：

`M1-PREFLIGHT / M1-LOCK / M1-FMT / M1-CLIPPY / M1-RUST / M1-HTTP-COMPILE / M1-VECTORS / M1-CONTRACTS / M1-PUMP / M1-SQL / M1-LANGUAGES / M1-COMPILE-FAIL / M1-PRESERVATION / M1-RUNNER-CONTRACT`。

`m1_contracts`校验精确ID、顺序、依赖、argv、正常expected_exit=0及全部case集合；不能只比数量。`m1_runner`串行执行、逐项验证，首次FAIL/UNVERIFIED后停止后续命令。

M1 preservation通过新入口执行原GROUPS全部非historical检查；historical责任由具名M1 anchors承担。原M0/Rust禁止负控保持。原计划列出的`test_baseline.py`不因此获得“本树默认全组必须为0”的新语义。

### 3.12 候选source/build/contract冻结与传播

#### 运行版文件

保留历史目标文件原bytes，新增正式运行版：

| 用途 | 新路径 |
|---|---|
| source | `v25/gate/source_manifest_m1_runtime_20261112.json` |
| commands | `v25/gate/commands_m1_runtime_20261112.json` |
| scenarios | `v25/gate/scenarios_m1_runtime_20261112.json` |
| inventory | `v25/gate/contract_inventory_m1_runtime_20261112.json` |
| attestation schema | `v25/gate/artifact_attestation_m1_runtime_20261112.schema.json` |
| anchor profile | `v25/gate/m1_anchor_profile_runtime_20261112.json` |
| runtime policy | `v25/gate/m1_runtime_profile_20261112.json` |
| 工程裁决 | 本计划§3.17，随候选绑定本计划SHA |

保留原M1 format/v约定，运行身份由显式路径和原bytes SHA区分；格式入口按§3.17 D6执行；禁止任意前缀匹配。

source覆盖实际Rust子模块、Cargo/toolchain/resources、compat、harness/tests/fixtures、v5/v6、oracle/SQL/loader、规范与自身。`source_identity`旧默认精确`v25-m0-source`，M1 caller显式`v25-m1-source`，二者使用同一严格展开逻辑。已有`v25/**/*.py`覆盖compat时不再叠加重叠glob。output、target、cache、原始证据及动态Result等不进入source aggregate。

#### 身份层次

- **候选共同输入身份**：source aggregate、规范/裁决、批准依赖、toolchain、feature图、构建策略、oracle与外部输入。
- **本批身份**：上述输入＋真实home/target路径、当前driver/binary SHA、命令、PGID/birth、restore mapping。
- 现有`candidate_key(builder)`保持本批真实绑定，不通过去路径或删字段强行制造跨批相等。
- 双fresh必须共同输入相同、两批均独立构建和验收；本批路径、进程与构建身份分别保存，不能跨批借receipt。
- 若现有验收器另有跨批binary相等要求，实施前必须按其原合同验证；不能静默归一化或宣称可复现。

#### binary冻结

M1-RUST之前binary状态为absent/pending，功能测试禁止消费。M1-RUST普通build生成pump/launcher，运行Rust tests后冻结：

`路径 / size / SHA / source aggregate / Cargo.lock SHA / features / toolchain / target /准确build argv`。

之后每命令前后复验。clippy、HTTP-COMPILE、compile-fail使用独立scratch target，不能覆盖正式candidate target。binary合法首次生成不是漂移，冻结后任何变化均停止。

source/toolchain/lock/features每命令前后复验；异常路径也尽可能记录after。EvidenceStore poison后禁止为了补receipt继续写。

#### 变更传播

| 变更 | 必须同步失效/更新 |
|---|---|
| 源码、规范、fixture或资源 | 新source身份；相关case映射；新fresh构建及依赖验收 |
| Cargo.lock/features/toolchain | package/checksum/feature图/build identity原子重冻 |
| IPC/ticket接口 | schema、Rust IPC、compat、case inventory同步 |
| command/case集合 | manifests、validator、runner、completeness同步 |
| attestation | schema与真实launcher验证同步 |
| restore epoch | 外部输入mapping及本批candidate identity重新冻结 |

任何源修都不能沿用739或旧candidate的behavior PASS。

### 3.13 测试命令、退出码与失败后置条件

以下全部是未来目标CLI，不是已实现入口。目录均为不同的新0700私有目录、文件0600/O_EXCL；仓库内仅允许`prompt-exports/`。解释器、esbuild、prepared cargo home和target必须显式绑定，禁止联网安装。环境固定`UV_OFFLINE=1 UV_NO_SYNC=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1`，使用批准OS guard、私有HOME/XDG/config、明确CARGO_HOME/target及秘密剥离；先验证工具已在，不触发uv/rustup自动安装。

#### B1恢复与full

新增测试入口的目标CLI：

```text
uv run python v25/tests/test_b1_recovery_controls.py
  --prepared-cargo-home <absolute-home>
  --evidence-dir <fresh-private-directory>
```

该入口仅执行入口、transition/schema小见证和原八控制；全部完成才exit0。真实compile-prefix接合由必需full在compile后、昂贵cases/native/prior前执行，使用原full资源合同；不可塞入15s/128MiB的窄控制预算。producer/readset静态核准与动态真实核验分开登记。内部child预期失败由父测试核准确reason后计正常通过。任何`--only`选择exit2且不产生B1 acceptance。

正式full继续使用原入口，通过上述已绑定bootstrap启动：

```text
python -I -B -c <冻结的stdlib bootstrap>
  <物理根> <outer模块> <入口身份>
  --mode full
  --prepared-cargo-home <absolute-home>
  --evidence-dir <fresh-guardian-directory>
```

bootstrap的内容、argv位置和hash作为执行工件冻结，不能每次手工改写。第二套full使用另一fresh目录、重新构建，单独调度。原outer内部继续传`B1_COORDINATOR_SOLE_PG_OWNER`。

| 执行 | 正常退出 | 限制与证明范围 |
|---|---:|---|
| 窄控制 | 0 | child15s/总1800s/private128MiB；不证明full资源或qualified seal |
| compile-only | 0 | 只证明构建，不授业务/PG/B1通过 |
| full worker/outer | 0 | 仍须最终outer terminal及协调独立验收 |
| 缺资源/能力 | 2 | UNVERIFIED；不自动重试 |
| 合同/差分/cleanup失败 | 1 | cleanup失败优先，保留全部raw与partial |
| 预期负控child | 指定非零 | 父测试必须核准确reason、零能力及cleanup |

原八控制精确名称保持：

`snapshot-start / static / file-boundaries / stream-schema / tiny-comparator-journal / qualification-rejections / compact-metadata / snapshot-after`。

#### Rust基础命令

```bash
cargo +1.96.0 fmt \
  --manifest-path v25/rust/Cargo.toml --all -- --check

cargo +1.96.0 clippy \
  --manifest-path v25/rust/Cargo.toml \
  --workspace --all-targets --no-default-features --features gate-fake \
  --locked --offline -- -D warnings

cargo +1.96.0 build \
  --manifest-path v25/rust/Cargo.toml \
  --workspace --bins --no-default-features --features gate-fake \
  --locked --offline

cargo +1.96.0 test \
  --manifest-path v25/rust/Cargo.toml \
  --workspace --no-default-features --features gate-fake \
  --locked --offline

cargo +1.96.0 check \
  --manifest-path v25/rust/Cargo.toml \
  -p pg-agent-pump --bin pg-agent-pump \
  --no-default-features --features live-http \
  --locked --offline
```

以上正常预期均0。由Python front-end设置独立CARGO_HOME、CARGO_TARGET_DIR、批准配置、OS guard和有限owner；fmt不加其不支持的locked/offline参数。禁止`--all-features`。

#### 14主命令映射

| ID | 实际front-end责任 | 预期 |
|---|---|---:|
| M1-PREFLIGHT | `m1_support`：工具、guard、规范、anchor、runtime profile | 0 |
| M1-LOCK | `m1_build_runtime --command-id`：正式lock与批准闭包、offline fetch | 0 |
| M1-FMT | 同front-end：fmt | 0 |
| M1-CLIPPY | 同front-end：gate-fake warnings deny | 0 |
| M1-RUST | 同front-end：普通binary build、Rust tests、冻结binary | 0 |
| M1-HTTP-COMPILE | 同front-end：live-http仅check，独立target | 0 |
| M1-VECTORS | `generate_m1.py --check`及PGNUM/v5适用性验证 | 0 |
| M1-CONTRACTS | `test_contracts.py --seeds 0,1,25` | 0 |
| M1-PUMP | `test_pump.py --seeds 0,1,25` | 0 |
| M1-SQL | `test_sql_boundary.py --seeds 0,1,25` | 0 |
| M1-LANGUAGES | `test_languages.py --seeds 0,1,25 --esbuild …` | 0 |
| M1-COMPILE-FAIL | `test_m1_compile_fail.py`，匹配正控及精确诊断 | 0 |
| M1-PRESERVATION | `test_m1_evidence_preserved.py`，含适用原GROUPS | 0 |
| M1-RUNNER-CONTRACT | `test_m1_gate_contract.py` | 0 |

四主产品脚本及最终入口：

```bash
uv run python v25/vectors/generate_m1.py --check
uv run python v25/tests/test_contracts.py --seeds 0,1,25 --evidence-dir <fresh-dir>
uv run python v25/tests/test_pump.py --seeds 0,1,25 --evidence-dir <fresh-dir>
uv run python v25/tests/test_sql_boundary.py --seeds 0,1,25 --evidence-dir <fresh-dir>
uv run python v25/tests/test_languages.py --seeds 0,1,25 --esbuild <absolute-esbuild> --evidence-dir <fresh-dir>
uv run python v25/tests/test_m1_gate_contract.py
uv run python v25/tests/test_m1_evidence_preserved.py
uv run python v25/run_checks.py --milestone M1 --prepared-cargo-home <absolute-home> --esbuild <absolute-esbuild> --log-dir <fresh-dir>
```

直接运行脚本与runner调用必须使用同一case集合和验证器。上述成功均0；单独脚本成功不等于M1 acceptance。

#### 必需负控及失败理由

| 负控 | 必须拒绝的原因 | 后置条件 |
|---|---|---|
| marker删除/坏bytes/非法归属 | 违反原依赖树及单调契约 | 不进入prior，原home保留 |
| stream/frame/exit不匹配 | wire合同不成立 | unknown或基础设施分类；有限cleanup |
| artifact/runtime变更 | 批准身份已失效 | 零launcher/backend spawn |
| required−1 lease | 无执行资格 | 零HTTP/spawn |
| replacement token提交旧outcome | 旧结果不能借新资格 | 零旧outcome settle RPC |
| Prepared隐式execute/重复execute | 消费资格越权 | 零新增IO |
| IPC同ID异内容 | 请求身份冲突 | 关通道并有限收尾 |
| capacity触限 | 未预留完整响应 | 触限操作零执行，无LRU淘汰 |
| permit Clone/Copy、Busy方法 | 违反静态能力边界 | 正确E0277/E0599；无关编译错不计 |
| both/neither transport feature | 必须恰选其一 | Cargo预期非零且命中原稳定诊断 |
| 旧M0入口含Rust | 旧阶段禁止生产Rust | 保留原`m0_production_rust_forbidden` |
| 空/漏/重复command、漏case、skip | completeness不成立 | incomplete，绝不complete |
| source/build/log hash漂移 | 候选或证据身份失效 | 停后续命令，保留失败 |
| M4子集或历史receipt替代 | 不属于当次完整继承 | M1不能complete |
| secret sentinel | 秘密越界 | store poison后不再写receipt |

#### 当次19继承命令

全部正常预期0，严格串行，顺序与原`commands.json`一致：

1. `uv run python v24/load.py`
2. `uv run python v24/s1/setup_db.py --self-check`
3. `uv run python v24/s1/test_ddl.py`
4. `uv run python v24/s1/test_g1.py`
5. `uv run python v24/s2/test_g3a.py`
6. `uv run python v24/s3/test_g2.py`
7. `uv run python v24/s4/test_g2b.py`
8. `uv run python v24/s5/test_g4.py`
9. `uv run python v24/s6/test_g5.py`
10. `uv run python v24/s8/test_g7.py`
11. `uv run python v24/s7/test_g6.py`
12. `uv run python v24/s9/test_g8.py`
13. `uv run python v24/s10/test_g9.py`
14. `uv run python v24/s11/test_g10.py`
15. `uv run python v24/s11/test_node.py --node`
16. `uv run python -m v24.host.plugin_smoke --multilingual-smoke`
17. `uv run python v24/s12/test_g11.py`
18. `uv run python v24/host/test_worker_phases.py`
19. `uv run python v24/ui/run_m4_checks.py --log-dir <fresh-dir>`

使用私有PGDATA bootstrap，不使用共享`.pgdata`。M4校验`only=None`、complete、34精确CHECKS、每行ID/group/argv/exit/passed/errors、日志SHA及source_before=after；不能只检查34这个数量。

任何执行失败：停止后续；保留raw/intent/receipt/partial；完成有限cleanup；PG owner只有在确认责任完成后才能RETURNED。cleanup UNKNOWN保留为失败，不能根据稍后进程消失回填。

### 3.14 资源预算与观测

| 域 | 原统计口径 | 恢复后的观测 |
|---|---|---|
| outer owned RSS | worker及已观察所有owned descendants；原实现还计入launcher parent RSS | 原Guardian原始样本保持，不能减项 |
| inner group RSS | 当前命令PGID内进程 | 原inner样本独立保存 |
| worker RSS | worker自身RSS | 从同次ps按worker birth/PID投影，解释outer峰值 |
| allocator/clone | Rust测试内分配事实 | 保持原resource角色，不当作OS RSS |

R21峰值owned_rss为2747531264，observed worker pid61405 rss2644640KiB；这支持worker是主要贡献者，不定位具体Python函数/对象。739改造是否有效仍U。【观察 H/U，E05】

B1 full保持：

- start free13GiB；run free8GiB。
- scratch max6GiB，5.5GiB中止。
- outer owned RSS2GiB；inner group RSS2GiB。
- output32MiB；command240s。
- Guardian14400s；外层14430s。

窄controls保持child15s、总1800s、private128MiB。不能把full载荷塞入窄控制后用其预算失败断言产品失败，也不能把窄控制阈值新增为产品gate。

新增观测只使用小记录：phase边界、catalog释放后、A2 compare前后、capture前后、seal消费前后分别记录monotonic时间、worker RSS、最近outer/inner样本引用及当前命令数。不记录大对象副本、不启用改变产品行为的采样框架。

2GiB条件下完成的证明只能来自合格完整执行的原Guardian采样和terminal；窄观测只能说明其覆盖窗口。D3已选择先控制与廉价观测；这只决定证据顺序，不改变最终双fresh full要求。

### 3.15 证据归档、恢复与新旧映射

恢复仅在未来得到执行授权后按需进行，本轮不restore/pack。

1. 按公开checkpoint确定所需顶层条目及传递readset。
2. 用archive manager校包SHA、manifest SHA和完整压缩流，再restore。
3. 核原bytes、exact set、权限、owner、mtime和xattrs。
4. 新device/inode/ctime单列，不能伪装历史值。
5. source/external输入冻结后，本次执行要求真实before=after。
6. 运行、读取或监视期间禁止restore/pack。
7. 相关进程结束、PG责任RETURNED、无读写监视后，pack新代；完整验证压缩流后才删除展开本体。
8. 旧包、旧manifest、旧receipt不覆盖；归档不提交，不改`.gitignore`。

`prompt-exports/**`或archive路径不可selection、searched0，不表示文件不存在。使用精确物理绝对路径读取；供无工具review方使用的摘录包含原路径、行、size/SHA及最小原文。【观察/规格，依据 E02、E19】

每次登记以下映射：

| 域 | 必留字段 |
|---|---|
| 历史包 | 顶层名、generation、archive SHA、manifest SHA、原receipt SHA |
| restore | restore record路径/SHA、原→新device/inode/ctime映射 |
| 本次读取 | 精确路径、当前size/SHA/metadata、readset before/after |
| 新候选 | source/build/contract身份及使用的restore record |
| 新结果 | 本批receipt路径/SHA、状态及证明范围 |

若`B1Inputs.external_identity()`的旧epoch绑定不能接受新restore身份，新增显式restore binding输入，保留默认旧行为；绑定必须验证原archive链和新映射，不能“忽略inode”。该输入进入candidate external identity，不能运行中选择最新文件。

### 3.16 协调独立验收与review对账

每个正式工作项使用新的RepoPrompt pair；旧准备pair不自动恢复。正式派工单必须包含：

- 单阶段Goal、精确可写路径与不可写路径。
- 上游release的候选/receipt SHA。
- 原Done when与准备义务逐项映射。
- 允许命令、预期退出、资源上限、PG owner、失败后置条件。
- 当前UNBOUND、证明范围、取消清理责任。
- 禁止暂存/提交/推送、越阶段或自行重试full。

协调独立核验必须读取实际产物，记录自身：

`actual argv / cwd / exit / stderr size与SHA / PID-PGID / reap / group observation / cleanup errors`。

`actual0/stderr0/group_gone`只有在实际成立时记录；测试允许的stderr不能静默丢弃。EPERM保持UNKNOWN。审计0只证明所审计域，不授产品PASS。

阶段release同时要求：

1. 精确义务集合无缺漏。
2. 原始结果和预期reason相符。
3. 当前候选source/build/external稳定。
4. 无skip/UNVERIFIED。
5. 清理合格，PG责任RETURNED。
6. 新scope review的material claim已逐项accepted/rejected/unresolved并引用证据；任何阻断项unresolved不得release。

有界review在新产品边界、所有权/持久化/协议改变或验收失败揭示新接缝时触发。已有API调查和准备完整性不重复做一般review；新的正式实现仍需scope review。review意见不自动成为新验收规则。

### 3.17 工程裁决与已定约束

用户选择Oracle adjudicates。本轮一次批量裁定以下三项，选项保留用于审计，结果及理由直接写在本节，不另建内容相同的裁决文档。裁决不授权开发或Git动作。

| ID | 裁定问题 | 选项及建议依据 | 不可变约束 |
|---|---|---|---|
| D1 | dependency转换谓词的复用范围 | 推荐在`m1_b1_contracts.py`提供纯snapshot/transition helper，新consumer使用；旧consumer先核producer/时序，仅在语义相同时接入。备选：只局部修`_command_files` | 原verify不改；真实树核验与marker单调不变量保留；无label豁免/预置marker/相邻全等新规则 |
| D2 | 编译前缀验证的执行位置 | 推荐复用同一validator，在每次必需full内、compile后且cases/native/prior前核真实prefix，最终再核完整284序列。备选：另开一次fresh compile-only后再full | 必须覆盖真实producer/intent/final/terminal，tiny witness不足；不能引入第二套谓词或删除最终prefix |
| D3 | RSS定位与下一次full的顺序 | 推荐先原八控制及小型分域观测，保留full原连续Guardian采样；不把未实测739称为已优化。备选：入口/seam后直接full | 窄控制不证明full，辅助预算不是产品门槛，不抬2GiB/减集/外移统计，最终双fresh不变 |

以下由原计划或当前任务直接确定，不交Oracle重新选择：

- **D4 私有稿**：按checkpoint精确restore/rebase，逐文件保留原SHA、新SHA、UNBOUND及义务。只有具名不兼容处局部重写；禁止整包重做准备。
- **D5 分发**：`run_checks.py`完成参数验证后、旧M0 preflight/store/contract之前，立即委派`m1_runner`的独立M1入口。M1 anchors只由该runner核一次；M0路径保持原样。
- **D6 格式**：按原计划§4.2，`source_identity(..., expected_format='v25-m0-source')`保持旧默认；M1 caller显式传原规定M1格式。精确枚举且仍用同一严格展开算法，不复制弱validator，不接受任意前缀。

#### Oracle裁决：M1-ADJ-RECOVERY-SEAMS-20261112

2026-11-12，已完成GPT路线给出D1=B、D2=B、D3=A；另一Opus路线未返回有效意见。以下按源码与本计划所列事实核准；失败路线不作为支持或反对证据。

| 具名claim | 来源 | disposition | 核准证据与理由 |
|---|---|---|---|
| D1共享纯snapshot/transition helper；旧consumer默认保留原全等 | GPT裁决D1 | accepted | 原verify允许合法marker增长，phase_facts却全等；suite:200/resolutions:72阶段不同，只能逐点审计 |
| D2必需full内compile后、begin/cases/prior前早核 | GPT裁决D2 | accepted | test_b1_contracts:50–61先compile；suite现有顺序提供插入点；最终仍核284完整序列 |
| D3先控制、小型观测，再双fresh full | GPT裁决D3 | accepted，偏好假设 | R21样本证明worker主贡献，739效果未测；窄控制有助先排低成本错误，但不证明full |
| 一套谓词/同一validator、两套fresh、不加产品门槛 | GPT组合检查 | accepted | 与原verify、八controls、284/607和双fresh约束一致 |

**D1落地。** `m1_b1_contracts.py`新增纯函数，输入是snapshot及从当前`DependencySources.manifests`派生的只读批准上下文；不IO、不改输入/markers_seen、不建service。精确四字段、真实批准摘要/计数、marker排序/唯一/归属及单调关系；125/7997从当前批准集合推导，不硬编码为容量。`phase_facts._command_files()`接入，intent/argv/admission/terminal/raw核验保持。`suite.verify_assertion()`和`resolutions.command_facts()`默认保持原全等；仅在producer审计证明适用同一增长合同且补该调用点正负控后接入，不批量替换。原verify和typed_equal不改。正负控为§3.3.2全部集合，真实树仍由原verifier证明。置信度高；若共享形成实际循环依赖或迫使旧阶段reason变化，只具名调整该调用点/落点，不恢复过强全等。

**D2落地。** `phase_facts`提供内部prefix核验入口，复用`_command_files()`；`suite.run_formal_candidate()`在outer资格检查后、`begin(builder)`前调用；此时compile已完成。核当时全部prefix的intent/final/dependency/request/ACK/terminal/raw/cleanup，并用原`builder.assert_stable()`核真实树；不调用业务evaluator、不产生phase seal。只记录prefix数量/顺序摘要/证据引用，最终与同批完整序列对应前缀核合。损坏intent、terminal、raw、dependency、cleanup或prefix漏行/换序必须在cases/native/prior前拒绝，用调用计数证明零业务；final仍全核284。默认不另跑第三套compile-only；具体故障需要时可定点诊断，不能代替full。置信度高；若原证据到compile返回时尚未终态，先修producer边界，不删检查。调度形态属于工程选择。

**D3落地。** `test_b1_recovery_controls.py`及固定controller先入口/transition，再八controls。suite在case返回/prior前后/A4前后，phase_facts在capture/evaluator/readset比较边界记录time/phase/command count/原样本引用；RSS只从对应原样本按批次/PID/birth/时间投影，缺样本明确未测。无新监控器/采样子进程、heap dump、大对象repr/deepcopy、catalog重建或重复evaluator。错批次/PID/混用inner与owned/worker域的引用必须被审计拒绝。原outer/process统计集合/限额/cleanup分类不改。置信度：证据顺序高、内存有效性未知；若观测扰动持有关系/预算，缩减为仅引用原样本，不删八controls。此项是偏好假设，用户可调整顺序，但不能削弱最终验收。

**唯一组合顺序。** 入口/transition小见证→八controls及廉价观测→full①内部compile prefix早核→原业务及各阶段产物生成后的动态producer核验→完整晚核/资源与独立验收→分别调度full②，执行完全相同的早核、动态核验和晚核。默认只有两套必需fresh构建。源修后两套都须针对新共同输入重新完成。

### 3.18 整M1 receipt、文档与Git收口

最终`acceptance-receipt.json`采用独立`format='v25-m1-acceptance'`，至少包含：

- `format/v/milestone/status/result_exit/state/milestone_acceptance/only`。
- B-HIST、B-M4、fallback、HEAD/branch/upstream/worktree/binding。
- 历史M0及M4引用的路径/SHA。
- 原规范、具名裁决、运行版source/commands/scenarios/inventory/schema/vector/delta/profile SHA。
- source_before/after及冻结面结果。
- toolchain/target、正式Cargo.lock、外部package/checksum、两个feature图。
- pump/launcher真实binary身份、构建argv及Fake identity。
- 每命令完整argv、exit/timeout/cancel、case ID/count/digest、日志path/size/SHA、terminal与cleanup。
- 104/3168×seeds、PGNUM、六语言、LOGIN/连接数/IDLE、guard profile及attestation。
- 当次19继承及M4 34项结果和receipt SHA。
- errors/unverified、证明限制、技术验收及Git授权状态。

receipt写完后重读，在receipt之外记录其原bytes SHA（不作自包含hash）；归档receipt、日志和manifest的关联。poison时不补写receipt，只保留已产生现场及终端稳定分类。

文档更新在source aggregate之外进行：

- `v25/README.md`：实际命令、状态、结果链接。
- 本次conformance matrix：合同→case→真实证据。
- deviation ledger：原六delta、具名修订和实际差异；无第七豁免。
- completion Result：B1双fresh与各阶段release、14/19/34、最终receipt SHA、M2/M3仍未完成、限制及Git状态；同步resume文档顶部当前状态，历史段不回填。
- `SQL_LOAD_ORDER=N/A：无新增SQL`。

提交清单由本稿文件表与实际受控diff逐路径生成，每行含：

`path / 新增或修改 / 阶段owner / 变更理由 / source或动态文档类别 / 验收引用 / staged检查结果`。

排除所有prompt-exports、archives、target、cache、binary、原始秘密和无关既有改动。

整M1全部通过、文档完成、清单可审阅后才进入Git步骤。先只读核对branch/upstream/remote与已有授权；若仍不能唯一确定隔离分支的集成目标，只在第一次Git写动作前向用户问一次。该问题来自AGENTS提交推送纪律及当前无upstream/未授权main的事实；Oracle不能代授权。不得提前因路由不明停止技术工作，也不得默认免push或擅自push main。

最终顺序为逐路径add→检查staged diff→一个`v25: <祈使句摘要>` milestone commit→按明确路由push。不得阶段提交、全量add、amend、force、`--no-verify`或`reset --hard`。【规格，依据 E20】

---

## 4. 逐文件影响

以下均为未来范围。未列入实际写集合的已有A1–A4业务实现只读复用；不得因新模块接线顺手重构。

### 4.1 现有文件：修改或受控扩展

| 路径 | 精确责任 | 顺序/限制 |
|---|---|---|
| `docs/plans/v25-m1-completion-recovery-2026-11-12.md` | 本完整规格；裁决后冻结规范身份 | 正式候选前冻结；receipt后不改 |
| `v25/run_checks.py` | M0 preflight前M1分流；新增M1参数与互斥参数检查 | 与完整M1 runner/validator原子启用 |
| `v25/harness/common.py` | 原计划§4.2显式格式入口；保持默认M0和全部展开拒绝规则 | 不改EvidenceStore秘密/poison语义 |
| `v25/harness/m1_anchors.py` | 新profile下具名m1 phase；原pre-a1分支保持 | 依赖运行版source/profile |
| `v25/harness/m1_b1_phase_facts.py` | D1/D2转换核验、早期接缝、readset无deepcopy比较、producer核准 | 原facts/evaluator资格保持 |
| `v25/harness/m1_b1_suite.py` | 昂贵段前核准调用；保持命令顺序及词法释放 | 与D1/D2落点一致 |
| `v25/harness/m1_b1_regression.py` | sealed prior/A4包装接合、显式失败传播 | 原prior执行body保持 |
| `v25/harness/m1_b1_resolutions.py` | seal consumer；按D1共享helper时共享转换验证 | 原事实计算body及六overlay保持 |
| `v25/harness/m1_b1_contracts.py` | 仅按D1共享helper时新增dependency验证原语 | 不改typed_equal/compare_one业务语义 |
| `v25/harness/m1_b1_identity.py` | 必要时显式restore binding；新候选输入绑定 | 默认旧行为不放宽 |
| `v25/harness/m1_b1_build.py` | compile-prefix检查接缝和显式输入传递 | fresh构建、原verify与资源门保持 |
| `v25/harness/m1_b1_outer.py` | 实际启动根/argv核准及小型分域观测引用 | 不减owned集合、不改资源/cleanup分类 |
| `v25/tests/test_b1_contracts.py` | 编译后、昂贵执行前恢复检查；新证据引用 | 原full集合保持 |
| `v25/rust/crates/pump/src/lib.rs` | 新模块声明、窄导出、sealed能力边界 | 随各模块增量编译 |
| `v25/rust/crates/pump/src/types.rs` | stats/outcome/ticket/permit相关类型 | 不改变原codec数值域 |
| `v25/rust/crates/pump/src/main.rs` | 替换拒绝骨架为bootstrap/current-thread owner/关闭链 | C4后；gate/live构造边界明确 |
| `v25/rust/crates/backend-launcher/src/main.rs` | 最小两项argv/execve实现 | B3实际链验收 |
| `v25/README.md` | 最终真实状态及结果链接 | 动态文档，最终receipt后同步 |

`Cargo.toml`、`Cargo.lock`、`rust-toolchain.toml`及两个crate manifest复用现有文件，不重建crate。若正式模块接线确需修改manifest，必须列出具体字段，保持批准依赖、版本、features及两成员集合；任何外部包/feature变更进入具名阻塞，不顺手扩依赖。

### 4.2 新增正式harness、gate与测试文件

| 路径 | 责任 | 依赖 |
|---|---|---|
| `v25/harness/m1_runner.py` | 独立串行runner、状态机、receipt | contracts/support/build |
| `v25/harness/m1_support.py` | fixture/guard/child/身份及保全适配 | 复用原有限owner和PrivateFixture |
| `v25/harness/m1_contracts.py` | manifests、exact cases、attestation、receipt验证 | 运行版gate |
| `v25/harness/m1_build_runtime.py` | 五个正式build command-id front-end | 原Build安全机制、正式M1身份 |
| `v25/harness/delta_compare.py` | 六delta目标比较及原四字段引用域 | 原rules不改 |
| `v25/tests/test_b1_recovery_controls.py` | 入口、transition、前置接缝、producer及八控制 | D1/D2、固定bootstrap |
| `v25/tests/test_contracts.py` | codec/journal/tool/provider/history/pricing合同 | A/B/C产品模块 |
| `v25/tests/test_pump.py` | spine/scheduler/owner/IPC/ticket/compat | C2–C5 |
| `v25/tests/test_sql_boundary.py` | 两LOGIN、事务、IDLE、clock、UI模板 | HostDb/UiControl |
| `v25/tests/test_languages.py` | 六语言、launcher、process、env/fd/guard | B2/B3/plugins |
| `v25/tests/test_m1_compile_fail.py` | 正负编译控及精确诊断 | 最终lib API |
| `v25/tests/test_m1_gate_contract.py` | completeness、source/build、receipt破坏负控 | runner/contracts |
| `v25/tests/test_m1_evidence_preserved.py` | 历史bytes、保护面、适用原GROUPS | m1 anchors |
| `v25/tests/fixtures/m1_cases.json` | 新具名故障/边界case输入 | 唯一ID及executor映射 |
| `v25/tests/fixtures/compile_fail/permit_no_clone.rs` | Clone负控 | 匹配正控 |
| `v25/tests/fixtures/compile_fail/permit_no_copy.rs` | Copy负控 | 匹配正控 |
| `v25/tests/fixtures/compile_fail/busy_no_model.rs` | Busy无model方法 | 匹配正控 |
| `v25/tests/fixtures/compile_fail/busy_no_tool.rs` | Busy无tool方法 | 匹配正控 |
| `v25/tests/fixtures/compile_fail/permit_no_clone_positive.rs` | Clone匹配正控 | 最终API |
| `v25/tests/fixtures/compile_fail/permit_no_copy_positive.rs` | Copy匹配正控 | 最终API |
| `v25/tests/fixtures/compile_fail/busy_no_model_positive.rs` | Busy model匹配正控 | 最终API |
| `v25/tests/fixtures/compile_fail/busy_no_tool_positive.rs` | Busy tool匹配正控 | 最终API |
| `v25/gate/source_manifest_m1_runtime_20261112.json` | 实际完整闭包 | 全阶段 |
| `v25/gate/commands_m1_runtime_20261112.json` | 精确14ID及19继承 | front-end已存在 |
| `v25/gate/scenarios_m1_runtime_20261112.json` | 必需case精确集合 | 各阶段executor |
| `v25/gate/contract_inventory_m1_runtime_20261112.json` | 合同→case→观察映射 | schema及规范 |
| `v25/gate/artifact_attestation_m1_runtime_20261112.schema.json` | 真实六语言/launcher身份 | B3 |
| `v25/gate/m1_anchor_profile_runtime_20261112.json` | 正式M1 anchor注册 | m1 anchors |
| `v25/gate/m1_runtime_profile_20261112.json` | J、IPC容量、features等固定策略 | 原裁决，不扩可调口 |

| `docs/reviews/v25-m1-completion-conformance-matrix-2026-11-12.md` | 当前M1覆盖证据 | 动态结果 |
| `docs/reviews/v25-m1-completion-deviation-ledger-2026-11-12.md` | 实际差异及修订状态 | 动态结果 |
| `docs/reviews/v25-m1-completion-result-2026-11-12.md` | 最终Result/receipt/Git状态 | G完成后 |

compile-fail文件名是本稿确定的正式目标名；若私有准备已包含更多匹配正控，全部保留并登记，不用一个通用正控掩盖imports/types差异。

### 4.3 私有稿rebase后正式化的产品文件

以下目的路径均须检查当前实际存在性；已有文件走受控修改，缺失文件新增，不能覆盖历史私有原件。

| 来源阶段 | 正式路径 | 内容 |
|---|---|---|
| B2 | `v25/rust/crates/pump/src/line_json.rs` | v1/v2纯协议 |
| B2 | `v25/rust/crates/pump/src/process_io.rs` | 完整有限进程生命周期 |
| B3 | `v25/rust/crates/pump/src/registry.rs` | 不可变批准及五字段绑定 |
| C1 | `v25/rust/crates/pump/src/provider.rs` | build/send/interpret、history、pricing、deadline |
| C1 | `v25/rust/crates/pump/resources/asia_shanghai.tzif` | 同源固定时区bytes |
| C1 | `v25/rust/crates/pump/resources/asia_shanghai.meta.json` | 来源/版本/SHA/许可 |
| C2 | `v25/rust/crates/pump/src/dispatch.rs` | 拥有型执行输入及facts |
| C2 | `v25/rust/crates/pump/src/worker.rs` | 共享spine与typestate |
| C2 | `v25/rust/crates/pump/src/plugins.rs` | 批准、schema、process、page/render组装 |
| C3 | `v25/rust/crates/pump/src/scheduler.rs` | single/fair纯选择 |
| C4 | `v25/rust/crates/pump/src/supervisor.rs` | owner、槽、任务与shutdown |
| C4 | `v25/rust/crates/pump/src/ipc.rs` | framing、dedup、容量及ticket引用 |
| C4 | `v25/rust/crates/pump/src/ui_control.rs` | 十verb/十二模板 |
| C5 | `v25/compat/__init__.py` | 无启动副作用入口 |
| C5 | `v25/compat/client.py` | bootstrap/IPC/等待/断连 |
| C5 | `v25/compat/db.py` | readers/recover/UI及raw-write本地拒绝 |
| C5 | `v25/compat/worker.py` | worker外形及ticket handle |
| C5 | `v25/compat/journal.py` | 只读快照/分页 |
| C5 | `v25/compat/registry.py` | snapshot生产与只读view |

B2/B3私有driver与fixture必须在rebase清单中逐文件列出正式落点、原SHA、新SHA和保留义务；拒绝骨架不能作为已实现driver迁入。未提供源码的文件名不得在本稿冒充已存在事实，正式派工前从checkpoint manifest机械展开并冻结清单。

### 4.4 只读复用

`m1_a1_deps.py`、原A1–A4validator、`m1_b1_admit.py`、`m1_b1_process.py`、ledger/terminal、原closure/prior controls、P0 `m1_preflight.py`、`anchors.py`、原M0 gate、v5、六delta/normalizer及所有历史receipt默认零修改。

v6及`generate_m1.py`复用已冻结PGNUM/phase等工件；新增合同向量使用独立版本化补充文件及精确index注册，不覆盖既有payload。具体新增集合由case inventory机械展开，不能glob猜测。

---

## 5. 风险、退出条件与兼容边界

本计划不迁移数据库schema、journal v1或旧批准身份，不新增ticket持久资格表。Python/Rust互读保留原journal bytes，失败不能重建空journal；新native批准不表示旧Python已支持其回退。新增IPC尚未产品接线，目标schema与匹配compat进入同一候选前不对外启用。停止独立Rust组合不撤销durable事实、不重放uncertain。历史M1目标文件以新运行版路径保留。archive restore改变存储身份，必须显式映射。

| 风险 | 可观察触发信号 | 停步与恢复条件 |
|---|---|---|
| 私有入口问题复发 | 实际argv与记录不同、错误导入来源、0 child | 停业务；修固定bootstrap并重新入口控 |
| marker误拒未真正解除 | 合法0→125仍拒或普通源码漂移被接受 | 停prior；修谓词和正负控，新候选 |
| 旧consumer语义被误放宽 | 原引用命令/时序与共享helper不相容 | 停D1落地；逐调用点对账 |
| A4/readset隐藏接合问题 | 正常producer输出被拒、字段hash域不符 | 停A4依赖，不调reason凑过 |
| xattr/行预算不闭合 | 合法metadata超过consumer承载 | 停seal；具名同步schema，不删xattr |
| worker仍超2GiB | 原Guardian resource abort | 保留失败、分域观测；定点修复后双fresh重验 |
| cleanup未知 | EPERM、未reap、group UNKNOWN/PRESENT | FAIL1；不以稍后消失改写 |
| B2被延期给C2 | 独立process测试仍依赖不存在owner | 不release B2；先完成生命周期 |
| PGNUM来源污染 | P回流A、H/N/P不等或阶段/reason变化 | 阻断批准项；必需项阻断则整体不通过 |
| deadline无法落实 | 固定ureq API编译失败、helper未join | 停C1；不在线补包、不用Fake冒称live |
| ticket越权 | Python outcome可写、重复execute产生IO | 停C4/C5；资格边界重验 |
| owner提前释放 | Completed提前settle、D+J未join却解锁 | FAIL；子进程负控必须检出 |
| runner假complete | 少ID/case、skip、M4子集仍complete | 停G；completeness必须先证伪 |
| source/build漂移 | 任一前后身份不同 | 停后续命令，新候选重验 |
| archive身份冒用 | 当前inode与历史相等被伪造或忽略 | 停输入冻结；显式restore mapping |
| secret/evidence poison | sentinel或写失败 | 停后续证据写，不补receipt |
| 第七行为差异 | 超出原六delta的可达差异 | FAIL；先具名修订，不加ignore |
| Git路由不唯一 | 无upstream且授权不能唯一确定目标 | 完成技术/文档后，仅Git写前询问一次 |

预防同类返工的固定措施是：实际outer/child argv分别核准；每个新增consumer附producer契约对照；合法fresh小见证先于昂贵全量；source变化立即新身份；review意见逐项对账；辅助脚本失败保留，不能改产品结果。

---

## 6. 工作分解、依赖与交付顺序

### 6.1 前置图

```mermaid
flowchart TD
    P[用户未来明确恢复执行] --> R0[R0 身份与本计划裁决绑定]
    R0 --> R1[R1 outer入口]
    R1 --> R2[R2 dependency转换修复]
    R2 --> R3[R3 前置seam与静态producer核准]
    R3 --> R4[R4 八controls与廉价观测]
    R4 --> R5[R5 双fresh full含动态核验与独立验收]
    R5 --> B2[B2 wire/process]
    B2 --> B3[B3 registry/launcher/六语言]
    B3 --> C1[C1 provider/history/pricing]
    A3[A3历史PASS及当前适用回归] --> C1
    A3 --> C2[C2共享spine]
    A4[A4历史PASS及当前适用回归] --> C2
    B3 --> C2
    C1 --> C2
    C2 --> C3[C3 single/fair]
    C3 --> C4[C4 owner/IPC/ticket]
    C4 --> C5[C5 compat/capabilities]
    C5 --> G[G原子gate与完整验收]
```

A1/A2历史PASS不重启阶段；其当前候选构建/codec义务仍通过正式依赖使用。G的纯manifest/validator开发可以在资源安全、无文件冲突时并行，但product execution保持关闭，不能提前release。G在同一正式工作项内分G1原子接线、G2完整验收、G3文档/逐路径Git准备三个检查点，分别对应§6.3第14–16步，不形成阶段commit。

**PG串行点**：B1 full、B3真实生命周期/PGNUM、C2数据库恢复、C4 IDLE/UI/shutdown、G的SQL/languages及19继承。每次只有一个owner；B1使用`B1_COORDINATOR_SOLE_PG_OWNER`，结束必须明确RETURNED。不能把fixture审计连接算作第三条产品连接。

### 6.2 工作项表

Size为剩余规划人日，不是墙钟或承诺。原42–60人日是整个原M1估算，不能当作当前剩余量；未知失败的修复成本不隐含为零。

| 工作项 | Goal | Done when | Key files | Dependencies | Size |
|---|---|---|---|---|---:|
| R0 身份/材料与裁决绑定 | 不重做准备，形成当前正式输入 | §3.17裁决绑定、精确readset/文件owner、历史与当前身份分清 | recovery计划、裁决、输入mapping | 未来恢复授权；只读准备 | 0.5–1 |
| R1 outer/bootstrap | 实际controller先能正确进入 | root/argv/import正负控；原0/8保持，新child真实启动 | B1入口包装、recovery tests、outer | R0 | 0.5–1 |
| R2 dependency修复 | 恢复原合法转换语义 | §3.3全部正负控；原verify不改；旧consumer逐点核准 | phase_facts；D1确定文件 | R1、D1 | 1–2 |
| R3 seal前置与producer | 提前发现昂贵后段接合错误 | 前置validator接线及小见证通过；A3/A4静态对照闭合、动态义务登记；真实prefix与动态producer在R5的full内核 | phase_facts/suite/regression/resolutions | R2、D2 | 1–2 |
| R4 八controls与分域观测 | 原controls真实执行 | 八名称精确、receipt/raw/cleanup齐；无虚假full资格 | recovery tests、固定worker | R3、D3 | 0.5–1 |
| R5 B1双fresh完整 | 原条件下完成B1 | 两套各284命令/6634请求/607义务/6679断言/30golden、三mutants、六overlay、A2 224813、A3 762+3locks、A4 PGNUM24672+27detector/229责任；每套动态producer/seal/consume闭环，RESOURCE004原角色保留；资源、outer、PG与协调核验合格 | B1 suite/build/seals | R4；PG串行 | 1–2 |
| B2 wire/process | 完整独立有限执行 | v1/v2、stdin/双pipe/持pipe/退出/取消/FD/cleanup全验，不延期C2 | line_json/process_io/languages | B1 release | 3–4 |
| B3 registry/launcher | 真批准与六语言链 | 19UNBOUND销账；三native真launcher、变更零spawn、PGNUM来源与attestation | registry/launcher/languages | B2 release；PG串行 | 3–4 |
| C1 provider | 请求/history/pricing与D/J | §3.6完整差分；connector可编译；Fake全生命周期；live仅check | provider/resources/contracts | A3、B3 | 4–6 |
| C2 spine | 统一执行恢复 | 12Done when及798拟case全部绑定执行；六delta/20stats/恢复不缺 | dispatch/worker/plugins | A3/A4/B3/C1；PG串行 | 5–7 |
| C3 scheduler | 两模式共享spine | 10Done when；104/3168×三seed产品执行 | scheduler/pump | C2 | 3–5 |
| C4 owner/IPC | 唯一owner及有限协议 | 15Done when；1542case绑定；D+J非零退出/两连接IDLE | supervisor/ipc/ui_control/main | C2/C3；PG串行 | 4–6 |
| C5 compat | 外形与能力封闭 | 20Done when；39接口/728case/48命令；四对编译正负控 | compat/compile_fail | C4 | 2–3 |
| G完整收口 | 正式gate与最终证据 | 14主ID、19继承、当次M4 34、全身份稳定及文档清单 | runner/contracts/manifests/tests | 全部release；PG串行 | 3–4 |

### 6.3 实施与原子落地顺序

1. **冻结计划与裁决输入。** 本轮只交付本稿。未来恢复时先绑定D1–D6，不重复P0/A1裁决和私有准备。
2. **完成R1。** 只执行入口smoke和负控，证明真实controller层已修；不启动昂贵业务。
3. **完成R2。** 最小dependency修复与正负控作为一个原子变更；不得先放宽consumer再补测试。
4. **完成R3。** 前置seam、A3/A4 producer对照和readset比较作为同候选可审阅变更；保持原facts body与业务顺序。
5. **完成R4。** 按D3执行八controls及廉价观测。窄记录缺样本明确未测，不外推full内存或制造qualified seal。
6. **完成R5。** 冻结新候选；每套full在compile后、begin/cases/native/prior前早核真实prefix。原`run_prior/live-return`之后，按A2/A3原evaluate/seal/最终consume时点核动态producer/readset；原`run_a4/live-return`之后，按A4原evaluate/seal/最终consume时点核动态producer/readset；末尾仍全核284命令。第一套独立验收后再分别调度第二套，执行同一完整检查集合，不复制evaluator、不提前读取未生成产物，不前移consume或改变原prior→A4状态机。任一失败停止B2放行；源修后两套重新完成。
7. **实施B2。** parser与process可分别编译测试；正式release必须同时包含完整生命周期、FD和blocked-spawn证据。
8. **实施B3。** registry身份验证先纯测试，再真实launcher与六语言；attestation schema和实际验证原子启用。
9. **实施C1。** 先纯build/history/pricing/TZif，再deadline connector编译与Fake生命周期；不得先以Fake放行未知live API。
10. **实施C2。** 按claim/prepare→execute/finish→reconcile/recover增量编译；最终只保留一套single/fair共用spine。
11. **实施C3。** 先纯选择对照，再通过正式spine完整运行9816 seed绑定；不能只跑oracle。
12. **实施C4。** owner与任务终止先于IPC接线；随后framing/dedup/capacity/UI，特别保留busy拒绝、同scope无观察及inline工具期间排队义务。目标ticket协议尚未对外启用。
13. **实施C5。** compat与最终ticket schema/Rust IPC匹配后，同一候选启用；compile-fail与匹配正控同步落地。禁止发布可写Python outcome的中间协议。
14. **完成G原子接线。** 运行版manifests、格式入口、m1 anchors、validator、runner分发、completeness/preservation同时启用。正式lock/features/toolchain/build identity和binary冻结策略同步生效。
15. **执行最终完整M1。** 14主命令后当次19继承及M4 34；所有PG严格串行，逐命令复验source/build。
16. **收口。** 生成并重读receipt、冻结SHA；更新动态文档；生成逐路径清单、卫生/秘密/冻结面检查。技术工作全部完成后再判定Git路由，按§3.18执行一个milestone commit/push。

### 6.4 References

以下引用均来自本次提供的冻结上下文；源码切片之外的内容不冒充已检查。

| 编号 | 工具可定位引用 | 本稿使用范围 |
|---|---|---|
| E01 | 本计划Background（当前取证）；原始证据见E02/E05 | 当前身份、阶段、B1集合与资源事实 |
| E02 | `docs/investigations/v25-m1-864a-stalled-acceptance-2026-11-12.md:1`，定位IF-0/IF-1/IF-6；`docs/reviews/v25-m1-resume-prompt-2026-11-10.md:3` | 暂停、H/S/U、入口0/8及结论边界 |
| E03 | `v25/harness/m1_a1_deps.py:56-115`；`v25/harness/m1_b1_phase_facts.py:355-405` | 原依赖树/marker契约及新增全等 |
| E04 | `v25/harness/m1_b1_suite.py:329-382`；`v25/harness/m1_b1_phase_facts.py:748-789`；`v25/harness/m1_b1_build.py:148-198` | compile/formal/capture顺序与seal |
| E05 | `v25/harness/m1_b1_outer.py:160-273`；`v25/harness/m1_b1_process.py:79-104`；`v25/harness/m1_b1_process.py:190-214` | RSS域、Guardian、cleanup分类 |
| E06 | `v25/harness/m1_b1_admit.py:1-54`；`v25/harness/common.py:298-310` | execve flags与import closure |
| E07 | `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1048-1055`，§6.2；同文件`1380-1405`，§9 | 后续工作项摘要/依赖及PGNUM修订；逐项义务另由§3合同/checkpoint/私有manifest展开 |
| E08 | `v25/harness/m1_b1_phase_facts.py:439-610`；`v25/harness/m1_b1_phase_facts.py:731-789` | A3/A4 readset、producer与事实身份 |
| E09 | `v25/run_checks.py:253-270`；`v25/harness/anchors.py:52-62`；`v25/harness/m1_anchors.py:121-143`；`v25/harness/common.py:229-295` | M0提前拦截、M1 phase与source格式 |
| E10 | 原计划§4、§6.3–§6.8；原计划§3.14、§6.3–§6.8，`docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1-1258` | G原子接线、完整集合、证据及Git边界 |
| E11 | `v25/harness/m1_b1_contracts.py:70-129`；`v25/harness/m1_b1_contracts.py:173-197`；`v25/harness/m1_b1_suite.py:242-288` | 完整比较、资源诊断与607义务 |
| E12 | `docs/reviews/v25-m1-b2-source-checkpoint-2026-11-11.md:1-15`；原计划§3.7及B2 checkpoint | B2准备范围、生命周期未完成 |
| E13 | `docs/reviews/v25-m1-b3-source-checkpoint-2026-11-11.md:1-16`；原计划§3.7及B3 checkpoint | B3拒绝骨架、19UNBOUND、正式义务 |
| E14 | `docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md:1-25`；原计划§3.8及C1 route | 固定connector/resolver与D/J路线 |
| E15 | `docs/reviews/v25-m1-c2-preparation-checkpoint-2026-11-11.md:1`；原计划§6.2 C2 | C2 12Done when、798拟case、未实现 |
| E16 | `docs/reviews/v25-m1-c3-preparation-checkpoint-2026-11-11.md:1`；原计划§6.2 C3 | 3272pointer、9816seed、10Done when |
| E17 | `docs/reviews/v25-m1-c4-preparation-checkpoint-2026-11-11.md:1`；原计划§6.2 C4 | C4 15Done when、1542case与owner边界 |
| E18 | `docs/reviews/v25-m1-c5-preparation-checkpoint-2026-11-11.md:1`；原计划§6.2 C5 | C5 20Done when、39接口、编译正负控 |
| E19 | `docs/reviews/v25-prompt-exports-archive-policy-2026-11-11.md:20-44`；`v25/harness/m1_b1_identity.py:91-172` | archive恢复映射与external输入绑定 |
| E20 | `AGENTS.md:7-72`；原计划§5.3 O5、§6.8；本计划Git边界 | 整里程碑提交推送与当前路由边界 |
| E21 | `docs/reviews/v25-m1-g-preparation-checkpoint-2026-11-11.md:1`；`v25/harness/m1_build.py:215-555` | G仍未正式实施、A1 CLI与构建复用边界 |

对原计划§3的详细产品合同，本稿保留其全部规范效力；本稿中的接口、状态、命令和失败后置条件是恢复执行所需的自足展开，不构成对原合同的替换或缩减。

## 7. 基线覆盖账与明确修订

本轮完整读取2580行Context Builder导出。它包含同一成功GPT路线的两份连续草案，另一Oracle路线没有返回答案；取两稿受支持内容的并集，重复段落归并到下表位置。导出中的工具包装、选中文件清单、重复叙述及半截引用表不是计划内容。

| 基线内容域 | 本稿落点及必须保留的细节 |
|---|---|
| Goal/当前状态 | §1–§2及Background；739身份、历史PASS/正式UNBOUND、H/S/U、0/8、marker静态不兼容、R21而非739的RSS证据 |
| B1入口/准入 | §3.3；物理根、独立globals、实际argv、每层flags、ACK先于exec、birth/PGID、零业务负控 |
| B1依赖/前置seal | §3.3及§3.17；闭schema、原树verify、marker单调/精确bytes、真实prefix早核、284完整晚核、旧consumer逐点审计 |
| B1 producer/readset/内存 | §3.3/§3.14；A3 ctime唯一例外、A4三token/hardlink/SQL域/ownership、27/229、xattr行预算、active与terminal、局部等价释放/比较、不预设full有效 |
| B2/B3 | §3.4–§3.5；两wire域、全生命周期/FD/blocked spawn、限额、批准A独立于P、五字段、native两argv、变更零spawn、真实attestation/六生命周期 |
| C1 | §3.6；拥有型build/send/interpret、全路径D、J5s、resolver实际handle、两层cache/latch、迟到uncertain/nonzero exit、history下一请求bytes、Decimal/TZif |
| C2/C3 | §3.7–§3.8；原token/恢复报告/20stats/六delta、纯scheduler、配额和claim guard、104/3168×三seed真实产品 |
| C4/C5 | §3.9–§3.10；唯一owner/两连接、四ticket状态/EOF竞争、32操作、canonical全bytes/4096/64MiB预留/分页背压、UI模板、compat只ticket/raw写本地拒绝、四对编译控 |
| G/identity | §3.11–§3.13；旧门禁保持、14/19/当次34、M1格式与新版本工件、正式build CLI、binary两阶段冻结、批次身份不归一化、exact cases/completeness/poison |
| 预算/归档/独立验收 | §3.14–§3.16；资源域与限额、按需restore原新映射、无人读写后新代pack、独立实际命令与清理、bounded review对账 |
| 收尾/文件/风险/顺序 | §3.18/§4–§6；receipt各身份域、动态文档、逐文件范围、迁移边界、依赖/PG串行、每项Goal/Done when/Key files/Dependencies/Size、Git前唯一询问 |

最终保真核对已逐行项核上述覆盖账：两稿的受支持内容保留、重复内容按主题合并，七条审查遗漏已恢复。显式file:line引用已核路径与行界，19条继承argv已与当前`v25/gate/commands.json`逐序核对；目标CLI明确标为未来接口，未运行产品测试。依赖图R0–R5编号已与工作项表一致。基线导出2580行、187910bytes、SHA256 `02ff60c3cc2132001f06539d2dc2c7cf514041d7e57337f8cb914dd3adee7c08`；完整读取和审查消费后仅清理本次临时导出，原历史证据及归档不动。

修订理由：原计划已确定的source格式、旧M0不变与准备资产复用不再作为开放设计题；D1–D3的裁决记录并入§3.17，避免独立重复文档；窄controls与真实compile/full预算分开；统一编译负控front-end名为`test_m1_compile_fail.py`，保留四个逐一匹配正控；生成草案的C2–C5编号是执行交叉索引，不能替代原Done when；引用表去掉依赖旧scaffold行号的循环引用。所有修订保持相同验证覆盖。


### 7.1 一次有界设计审查对账

报告：`docs/reviews/v25-m1-completion-recovery-plan-critique-2026-11-12.md`。审查对照1244行中间稿与2580行完整导出，0 Blocker、3 Major、4 Minor；行号属于当时稿，最终以本节落点为准。本轮未运行产品验收，所有结论均为计划/静态接缝核验。

| finding | disposition | 最终修正及证据 |
|---|---|---|
| M1 B2异步接口/四类失败泛化 | accepted | §3.4补异步Result、四类内部失败与零spawn/uncertain/失监/cleanup后置；不新造稳定reason，不改变v1/v2分类，依据export第一稿§3.4与原计划§3.7 |
| M2 C1 epoch、floor、Fake矩阵遗漏 | accepted | §3.6恢复原ticket/epoch、禁止timeout floor/not_zero、终态不改history/outcome/不二settle和逐项故障矩阵；已独立复核C1 route:13–23 |
| M3 R5动态核验先于产物生成 | accepted | §3.17/§6.3明确两套full同样执行：prefix早核→原业务产生→原evaluate/seal/consume时点动态核验→完整晚核；不提前consume，已核phase_facts:848–885 |
| m1 R5验收行计数弱化 | accepted | §6.2明确284/6634/607/6679/30golden、三mutants/六overlay、224813、762+3locks、24672/27/229和RESOURCE004角色 |
| m2 lease下界身份泛化 | accepted | §3.7绑定effect/原token/ticket-driver epoch，保留所有算子/取整；原计划§3.8/§3.10 |
| m3 attestation/UI/compat字段省略 | accepted | §3.5 attestation七identity与依赖清单，§3.9原manifest/bytea bytes，§3.10完整签名/默认值；原计划:397、527–616 |
| m4 Done when引用把摘要当全集 | accepted | Background及E07改为摘要/依赖；§3.7强制原合同/checkpoint/恢复后manifest逐项映射，生成编号不冒充原编号 |

未发现需要重开D1–D6的具体反证；不启动第二轮一般review。设计审查的私有包未展开、未逐case执行等限制保留，后续实施按相应Done when实证，不能据本报告填PASS。

## 8. Open Questions与执行交接

工程未决项由§3.17本轮裁决关闭。唯一权限性问题保留到技术和文档完成后：若branch/upstream/既有授权仍不能唯一确定M1集成与push路由，只在第一次Git写动作前向用户确认；Oracle不能授权main。

下一工作流使用`rp-orchestrate`，明确引用本计划并恢复执行授权。恢复时核实际身份，不假定739未变；各正式工作项使用新的RepoPrompt pair。当前规划结束不启动实现、Cargo、PG、full、provider或archive操作。

