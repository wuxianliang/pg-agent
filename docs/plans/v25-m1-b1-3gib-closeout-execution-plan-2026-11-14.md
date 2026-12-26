# B1 3GiB 收尾执行计划 — 2026-11-14

**Oracle reconciliation**：group `F9540C79-5B21-4E16-9BE8-0A892919D3B3`，L1 `new-chat-86D364` / claude-opus-5-5、L2 `new-chat-oracle-2-CD5AFE` / gpt-6.1-sol-xhigh，2/2 completed，无缺失lane；完整回答已读至end-of-group。逐项处置见同日 `docs/reviews/v25-m1-b1-3gib-plan-oracle-reconciliation-2026-11-14.md`。

本计划实施用户已授权的3GiB修约及其必要的新执行链。campaign统一为 **B1-3GIB-C01-20261114**（简称C01），新主候选P3。旧2GiB P STOP/Q NOT_TRIGGERED、32 PROVED/14 FAIL/26 UNKNOWN及旧PG责任保持历史原义，不追认为通过，也不阻断这个新授权campaign。

## 1. 身份、范围及机会

物理根 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`；worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。修改前source750/closure46 aggregate `9691f40530a9241365e44e8b86c3f880577271adb9a4b30cf7b3cdc8ac167615`；新身份由实际字节重算。

权威修约：`docs/reviews/v25-m1-b1-rss-3gib-amendment-2026-11-14.md` / `M1-ADJ-B1-RSS-3GIB-20261114`。本计划前向落实旧closeout合同的资源边界及新执行机会；旧冻结计划和私有原件不改。

- owned（含live foreground parent）与inner group sampled RSS上限均为 **3221225472 B**。采样、比较方向、身份域、原因码不变，不引入caller可放宽的环境变量/参数。
- 其他预算：command240s、output33554432B、start13958643712B、run8589934592B、scratch6442450944B/abort5905580032B、Guardian14400s/owner14430s、0.5s采样目标、125packages/7997files/jobs1。全部原业务谓词、comparators、proof_validator、PG/network/事务义务不变。
- P3机会：prefix1、FULL1 1、FULL2 1。独占launch-intent发布、开始交给原生产owner链即消耗；后续启动失败或是否启动UNKNOWN均不得重启该lane。静态/targeted controls/preflight拒绝不消耗机会，保留每次attempt。
- prefix实跑后若改变任何候选源码，停止该候选后续链，不沿用旧prefix/FULL。prefix前可有限修正WP1并重核受影响域，不构成生产重试。
- full finite remaining0，不重跑。Q不提前实施；仅新P3唯一prefix独立失败审计满足原§4.4/§8全部正面条件才可转一次Q，另行新候选重走其原资格链；UNKNOWN不触发Q，FULL失败不得转Q，无第三候选或无限重试。本条保留原条件分支，不制造额外用户确认门。
- B1非新增独立Git milestone；M1仍INCOMPLETE。此范围不暂存/提交/推送，不切换或修改main；B2只解锁入口，不实施。

新私有根：`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/`；0700目录、0600文件、独占创建。所有旧包不覆盖。Oracle原export：`/Users/wxl/Projects/pg-agent/prompt-exports/oracle-plan-2026-11-14-144906-new-chat-86d364-462d.md`，作为只读计划输入。

## 2. WP1 — 最小实现、资格及静态独立接受（large）

目标：三个源码文件的原子预算修订、实际分支有限控制、FULL C01/C02修正及闭合新包。无生产启动。

### 源码与资格

1. `v25/harness/m1_b1_process.py`：新增具名常量 `B1_SAMPLED_RSS_LIMIT_BYTES = 3 * GIB`；LIMITS.group_rss_bytes引用它。inner原`>`判定不改。
2. `v25/harness/m1_b1_outer.py`：沿原导入路径复用同一常量，capability owned_rss及owned `<=`执行点均使用它。
3. `v25/tests/test_b1_recovery_controls.py`：PLAN fixture/import使用同一常量；旧私有FROZEN包不改。

源清单及旧frozen689均包含 `docs/designs/v25-rust-control-pump-2026-11-06.md`；Oracle“689均为Rust且本次全部字节不变”的概括不成立。其在WP1前完成的3GiB文档修约是用户已授权的candidate差异，需与三个实现文件分别列明/绑定新SHA，不回滚文档，也不因该差异自动全域重跑。仅该文档pin作具名前向例外：实际记录688项当前bytes exact、1项1792B文档追加（移除这唯一新增段恢复旧size/SHA）；canonical/lib批准插入和三函数字节保持。后文“frozen689保持”均指此限定下的业务冻结面，不冒称689项当前字节全等。source/closure与七域按实际输入核对。

本轮不改regression/suite/phase_facts，不加writer intent/phase/abort插桩。诊断插桩不能保证SIGTERM留证，当前收益不足以引入生命周期新资格。三函数run_prior/run_a4/_request_bytes_equal、frozen689、canonical/lib insert-only和非B1 2147483648字段保持字节。b1_build_profile无RSS字段，不改。source集合预计750、closure预计46，均实际核对，不强行写旧数量。

按旧DP2实际 `QUALIFICATION-DOMAINS.json` 七个原ID和输入集生成恰好七行的 `QUALIFICATION-REBIND.json`：未变输入/条件精确复用；仅candidate/path包装变化则重绑定并证等价；预算源码/fixture/FULL映射及真实反向依赖重跑targeted controls。不得因aggregate变化一概废除，也不得无证迁移。

有界R4沿原命名谓词、check_count1及批准statement inverse，在新候选上发布新收据；不重跑昂贵original8/68/9parts或full finite。具体命令从实际已接受domain的argv及当前parser实例化，新evidence目录；不得把旧完整driver当作targeted控制运行。

### 四层控制与FULL修正

私有 `guard-controls-v1.py` 验证声明、执行、spec和reader/recipe四层：真实生产code object/资源分支，隔离协作者，不分配3GiB内存、不启动PG/provider、不另写比较器代替生产分支、不改生产模块globals。高于旧2GiB与3GiB整点接受，3GiB以上拒绝且reason保持；预算混配、旧字面值、比较方向变异拒绝；补AST/值检查定位漂移。

新 `dp2-v6/full/full-reader-v3-3gib-c02.py` 和schema仅修私有映射，原prefix共享包不改：

- A2/A3/A4 seal278前缀，最终284及完整late joins。
- 全局61 observations，原前25条不变，a4-after=00024（commands278）；六轮A2→A3→A4的完整key before/after严格相邻，共18consume/36端点，commands284；最后00060为第18次A4:consume-after，其后无观察。
- 六轮来源构造、registry[6528]、obligations603–606。针对新源及准确matrix/registry/overlay重新静态核对，不从actual择次数；每次seal/readset/facts/时序/资源样本及完整proof_validator保持，不去重。
- synthetic positive **exit3**、negative **exit2**、driver actual **exit0**。不是“三个正控/两个负控”的强制数量；覆盖schema、61条完整schedule及错误seal/final/digest、旧6tail、缺增轮、错序错配、短key、中间关联/样本、末端及尾后追加。维护外层pins让变异命中目标分支。synthetic不冒充生产。

### 新包、reserve及入口

新 `dp2-v6/`：recipes、prefix/supplemental复用新pins、FULL-only新reader/schema、source/closure/test-profile、reserve及 `lanes/{prefix,full1,full2}/`。旧outer payload是源码副本，必须用新bytes构建，不能执行lanes-v05。spec/owner/prepare/FROZEN/recipe/reader全部绑定3GiB。

从v5实际生成工具及模板复制新版本，按实际依赖更新全部反向pins：source/recipes/qualification→spec→owner/helper/preflight→manifests→package→caller/launch→delivery。差异逐key/逐hunk对账；允许资源/candidate/路径/FULL纠错及必要反向依赖，不以Oracle的示意key白名单遗漏实际生成字段。未来binary/PG birth/actual delivery按原阶段绑定，不虚造静态值，不前置未来输出。

每lane original_campaign_history只读引用旧失败及PG未交还pins，explanatory_only=true/receipt=false/changes_PG_owner_state=false；新lane pg_owner_before=NONE仅描述自身。无“先恢复旧PG”新门。

reserve逐项按已接受PAYLOAD-EMPIRICAL-CHARGE-1、METADATA-FINITE-ACCOUNTING-1及xattr条款重算，核writer/payload/fs适用域，保留经验保证限制。旧R为对账输入（prefix182984704/full1 183222272/full2 183144448B），不直接沿用旧总R、不设旧总R下限、不计入baseline整体运行增长、不双扣已物化项。新增supplemental/index/delivery和私有新输出完整列账。

只在复用原固定入口不足时新增小型ROOT-ENTRY.py/ACTION-MAP.json，作为冻结argv路由、不得成为驻留parent/新业务门。命令controls、prepare/launch/audit各lane、release绑定实际parser/配方；不手拼runtime tail。静态接受保持独立审计者+root责任，实施者的accept-static命令不能自授接受。

**Done when**：实施者交付实际diff、新身份、七域处理、所有适用controls实际argv/exits、无环闭合包和R逐项账；非实施者只读独立审计接受；root核pins与关键字段签唯一 `ROOT-DP2-ACCEPTANCE.json`（launch_authorized=false）。WP1可并行源/资格与私有FULL/包准备，明确文件边界；包最终冻结依赖源/资格交付。

控制红可有限修复并保留失败attempt，只重跑受影响项；若必须改frozen689/三函数/业务谓词则报告具体冲突，不暗改。

## 3. WP2 — 严格逐批生产与独立审计（large，依赖WP1）

### 空间准备

唯一准入：**F_launch − R_unmaterialized >=13958643712B**，并保留原运行期8GiB/6GiB/5.5GiB guard。space-input的15.6/21.5/23/25.8GiB门撤回，历史whole-run增长仅作风险信息。

依既有2026-11-11归档授权，在无lane监视窗口，先核新依赖闭包和被选目录无活动owner/writer/PG。优先pack `v25-m1-p0-repair-20261109-final`；已有archive不能代替本次完整压缩流/源exact-set/metadata验证，按manage_archives.py pack新代次成功后才回收。若不足，逐项处理space-input B中13个exact候选，排除a2/a3子集、caller-profiles、leaf-oracles及所有当前11-14原证；有活依赖则跳过，不机械必做全13项。

为降低run-free失败风险，可按政策依次pack `v25-m1-recovery-r5-preparation-20261112-01`、`v25-m1-recovery-r5-current744-preparation-20261113-02`、`v25-m1-b1-validation-preparation-20261113-01`，前提工具/配方已脱离这些活路径且无监视owner；第三项仍被新生成工具引用则保留。不设人为free目标。每项核验失败保留源并报告，不改archive根旧内容、不泛化全项目审计、不拿其他历史PG责任阻归档无关目录。

FULL1整批至少保持展开到FULL2独立审计结束；占用反映于当次F，不重复reserve。每lane前实测、空间不足只阻launch，不篡改门槛。runtime期间禁止pack/restore。

### 执行与接受

每批prepare→原root release→冻结caller/EXECUTE-ONCE/owner链→终态→非生产者独立审计→root窄接受。上一批被接受后才开始下一批prepare/launch，三份静态包可先生成。

- **prefix**：原§7.1全部义务，278commands/23compile、A2两轮/完整比较、A3/controls、两278seals、三AFTER、supplemental，三层actual exit2、专用诊断reason、outer.error null、无其他失败；无A4/PG/formal，缺字段不默认为false，新lane RETURNED_UNUSED；不consume。
- **FULL1/FULL2各自**：原§7.2全域；三层actual0；284commands、6634requests、607obligations、6679assertions、30golden/3mutants/6overlays exact sets/proof；A2 224813、A3 762/3locks；seal278/18consume/61observations；H42=42、4integer envs、typed_equal/三gap空；PGNUM24672/27detectors/229responsibilities、soleowner/admission/tokens/IDLE/事务及RETURNED；资源/监控/清理/源/Python/external before-after与supplemental完整。
- 新owned/inner sampled<=3221225472B；worker/native maxrss分列。vm_stat只作信息，不增宿主内存门，不停止无关用户进程。
- 独立审计读取actual，不重跑producer/evaluator/consume、不补工件。实际exit0只代表audit完成，verdict ACCEPTED才解锁。root核关键raw及pins，不冒称重复全量审计。

**Done when**：同候选三批各自独立接受；共同身份域一致、lane特有fresh路径/binary/PID/PGID/birth/metadata分列。root签各lane接受收据，记录机会已耗。

失败后保留actual/classified/reason/source/monitor/evidence/cleanup/PG及最后事件，不回填UNKNOWN。prefix仅按原Q条件，FULL失败立即停止、不调下一批/Q。审计工具映射缺陷可前向修正后只读重审，不重启生产；若涉及原接受谓词改变，报告具名冲突。不得在结果出来后择schema迎合actual。

## 4. WP3 — B1技术release（small，依赖WP2）

新增同日或实际完成日的B1 3GiB result/reconciliation及私有 `B1-RELEASE-RECEIPT.json`。精确引用三批actual deliveries/audits/root接受、新source/profile、七域处理、跨批共同/独立身份、原全部义务和资源覆盖。旧2GiB失败保留。不改产品formal evidence中acceptance/business/m1 false语义。

更新当前总计划B1进度、README、conformance/deviation/progress相关段；冻结deep plan/旧receipts不改。B1 release合取条件全部成立方标release=true/B2入口解锁；M1 INCOMPLETE，不实施B2或Git写。缺任何实际接受保持未release。

## 4.1 实现 review 后的具名前向修订（生产启动前）

权威对账：`docs/reviews/v25-m1-b1-3gib-c01-implementation-oracle-reconciliation-2026-11-14.md`，Oracle双路2/2，r3独立审计REJECTED。F01–F06/F08是私有prepare/reader/binder对真实生产形状的映射纠错：history PENDING域、6679 registry/6692物理receipts、具名resolution字段、清理后PG及固定/tmp历史身份、prefix诊断字段、outer实际schema/文件SHA、external/Python实际结构；均保留原业务集合/proof及失败拒绝，补受影响真实形状控制。旧r3不覆盖，不能以其已绿synthetic控制授静态接受。

F07是新增的实际生产阻断：`m1_b1_resolutions.py:rebase_facts`仍按旧691对design全bytes检查，独立文档inverse收据不影响这个调用。本条将§2三个RSS文件之外的最小生产修订范围具名增加为该函数内**唯一design1792B exact inverse例外**：实际核当前整文件size/SHA及唯一授权追加段，恢复旧51257B/SHA再执行原旧row判定；688项、原canonical/lib、三函数/Rust/其他比较器及旧691manifest不动。不允许任意append、改旧baseline或回滚3GiB修约。原七域按实际输入补定向资格/生产code-object控制，未变RSS域精确复用，full finite remaining0不重开。

prefix尚未启动，允许在C01内取得新candidate；f27 source/v2资格和r3包完整保留，后续最终包必须等F07新的source/closure/七域pins，不得混用旧aggregate。静态独立接受、root及逐批生产门保持原样。delta仅审具名修改、相应controls/反向pins/reserve变化，不泛化重审已证域。

## 5. 可变执行清单

- [x] 文档3GiB修约及五入口一致；双路Oracle计划已读并具名对账。
- [x] WP1a实施交付：最小源码、21项实际分支控制、新source750/closure46（aggregate f27ed17f73480757b03bdfac8a22f6c61495ef7b025e56f6af552ac0eaac500a）、七域rebind交付。原full-entry磁盘拒绝actual1保留；真实磁盘fresh重跑actual0，环境pending已解除。最终qualification manifest v2 5172B / abce23867e01e42819d6b67319d50c09291f4823410bc3c94f0806be194b2166。schema/supplemental域仍由WP1b最终集成，独立静态接受尚未授予。
- [x] WP1b实施交付：FULL-only reader/schema/25controls、四层25项、reserve与三lane静态包已封存。最终seal FINAL-STATIC-DELIVERY-v6-r3.json 20120B / 73f2105a3ef3fc6555be345ebae65fa0941d61fc6f2e7fa52941ef8a76a98f8f；root已核pin，尚非独立静态接受。WP1a独立checkpoint已通过（收据53807B / 23efebf54f90649341ca2e17097108ee2ab61b8162e82c5f8514ed0775f7eb42），同一审计者继续全WP1核验。
- [x] WP1实施review修订（最终r5＋r6-I12组合已独立接受，以下过程原样保留）：F01–F06/F08私有映射前向包已交付，delta独立审计进行中。当前唯一最终包为 dp2-v6/revisions/r5-static-v3/FINAL-STATIC-DELIVERY-v7.json，250591B / a5fcc27a6f0a71d0a27989d8c2815ed022a7d35c209b0916f40f2514d28c6989；报告 docs/reviews/v25-m1-b1-3gib-c01-static-package-result-v3-2026-11-14.md。root绝对路径只读复核actual0：644工件/750source/3825fresh captures/347无环边；先前相对--seal参数被exact-path断言拒绝，未写工件，按报告绝对路径重试通过。此完整性结果不是独立接受。F07源码/v3资格已交付，source750/closure46，aggregate755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd；21 F07控制/B1Inputs/有界R4 actual0，root已核FINAL-SOURCE-QUALIFICATION-HANDOFF-v3.json4191B / 9e97aae1c31b71511bf26cf4080f76df2bf7e252076174c076cca4afff5e98aa及七域v3 pins。非实施者F07delta已范围内接受，收据39846B / 8257d31ff7f4d3580eda90118699bfeb0233e8a15e1f95a7492f62ffe6c3d0f1，root已核pin/空findings与launch_authorized=false；WP1b及全WP1仍待接受。r3仍REJECTED，旧f27仅历史，尚未生产。
- [x] WP1：独立静态接受及root接受。最终I12独立收据28784B / 9818bd3e4a24035e55a80cb43065d4e838db4371f97000727e0f0816c67b0958，ACCEPTED/findings=[]，合并r5可复用域及F07；root核全部750source和最终pins，签ROOT-DP2-ACCEPTANCE.json5178B / 1a3053bd53690b9fc1db8be88f2953a8f64e0a18f49bd3c8278414647722aa14，launch_authorized=false。r6 seal85108B / 8f29453d36874acad093bc9525996e82886213e2414cc19aec5248b2504aa025；最终reserve prefix183300096/FULL1及FULL2各183623680。root另发prefix专用dispatch，FULL前驱门不变。以下为拒绝过程历史：r5 delta独立审计50项完成，唯一D01/I12 caller预检拒绝后再进入缺陷，verdict REJECTED；收据24659B / 8de379fe12d24df85b9f7eff0017b5a0c3ef844635b042c028b57422b42cefb5，root已核实。F01–F06/F08、reverse pins、reserve、权限域可精确复用；F07接受不变。首次调用无已发现即时阻断。现仅前向修caller fresh execution-NN及必要引用，同时保持lane全局生产交棒后/UNKNOWN禁止重试；不改候选源码或重开资格。
- [x] WP2：受控空间处置及prefix独立接受。C01唯一prefix execution-01完成278commands/23compile，三层actual2、reason=b1_a2_memory_prefix_stop、outer.error=null、clean/RETURNED_UNUSED。72原义务及r9具名工具delta已完整独立ACCEPTED：PREFIX-INDEPENDENT-ACCEPTANCE-RECEIPT.json11866B / 46aa6437b388424ebb8f31c7922bcc662d6af3061e8dd68be456d095c8f4f4d6；root核24直接pins、72 ACCEPTED状态、750源码及关键raw，签ROOT-PREFIX-ACCEPTANCE.json5602B / 98c2ed7c9fa7684efca48dd5a106c483e6441010ed52240c4c98f1f09d187fdc。audit03顶层actual0，21schema全PASS，内部schema3由原独立timing义务闭合且原状态不改；postrun D超模板预估按原经验方法留账，不追改launch。旧r8/audit01/02失败保留。prefix机会已耗，不重跑；FULL新静态delta尚待独立/root接受，尚未prepare/launch。
- [ ] WP2：FULL1独立接受。
- [ ] WP2：FULL2独立接受。
- [ ] WP3：B1技术release及收尾工件。

本清单由root随实际收据更新。计划不是生产保证；3GiB完整路径仍须实跑，任何失败如实记录，不用新文档代替实现或验收。
