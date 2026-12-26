**Oracle reconciliation**：2/2 completed，无缺失lane；完整export已读至 `End of Oracle group: 2 lanes above.`。本次用户已授权3GiB及Oracle新计划后执行；不追加同义用户确认门。

# B1 3GiB 新campaign计划 Oracle 对账 — 2026-11-14

group `F9540C79-5B21-4E16-9BE8-0A892919D3B3`；L1 `new-chat-86D364`（claude-opus-5-5）、L2 `new-chat-oracle-2-CD5AFE`（gpt-6.1-sol-xhigh）。export工具返回精确路径：`/Users/wxl/Projects/pg-agent/prompt-exports/oracle-plan-2026-11-14-144906-new-chat-86d364-462d.md`。实际读取绑定worktree对应文件，57120 B / SHA256 `b2ea309c87f63b620ffd0c3333196ddb8e31b6775f3a3779cad369370ea52829`；root已实读核验。历史2GiB裁决不改。

执行权威：`docs/plans/v25-m1-b1-3gib-closeout-execution-plan-2026-11-14.md`。统一campaign ID `B1-3GIB-C01-20261114`，私有根 `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/`。L1简称C01与L2日期后缀不构成两个campaign。

## 核对证据

E1=用户最新授权及3GiB修约/五入口；E2=原closeout计划§4.4/§6/§7/§8/§9和R02最终裁决；E3=已直接读取的process LIMITS与outer capability/tick判定源码、test fixture；E4=v5 ROOT-DP2-ACCEPTANCE（7037 B / `2d8d1684561ae57804cff609ee6bfc2a41871eafc3030238ed09e410d252747a`）、其七域和生成工具（后者由实施者逐项核验）；E5=重复consume静态报告/SCHEDULE与C01callee证据；E6=新只读oracle-input/space-input及原归档政策；E7=已接受reserve/xattr具名对账；E8=本次Oracle双路全文。

下表accepted只接受设计/界定，不宣称尚未实施的控制或生产通过。每行一个disposition，合并项保留所有来源。实施中尚未产生的证据由计划Done条件约束，不用伪造PASS填补。

| ID | 来源 | 实质主张、证据与处置 | disposition |
|---|---|---|---|
| C01 | L1 §3.1；L2 §1/2.2 | 新授权容许一条新3GiB fresh278→FULL1→FULL2→release链；旧机会不消耗新机会，旧失败不追认。E1/E2 | accepted |
| C02 | L1 §3.1；L2 §2.2 | 新owned含live parent和inner均3221225472B，sampled threshold；其他预算/业务义务/finite remaining0不变。E1/E3 | accepted |
| C03 | L1 §3.1；L2 §2.3 | 三批各一机会，逐批接受解锁，静态/targeted controls/preflight拒绝不消耗，失败attempt保留。E1/E2 | accepted |
| C04 | L1 §3.1 | 仅以Popen为消费边界，在launch交棒UNKNOWN时可能允许再次执行；采用L2更保守的独占launch-intent/开始交棒即消费。E2身份/UNKNOWN语义 | rejected |
| C05 | L2 §2.3 | launch-intent发布后启动失败或是否启动UNKNOWN也不重启lane。E2/E8，有界机会且不新增业务门 | accepted |
| C06 | L1 §3.1；L2 §5 | prefix前源码修订回WP1受影响域；prefix实跑后源码改变停止后续，不能迁移旧prefix/FULL。E2 | accepted |
| C07 | L1 §3.1 | 即使新prefix严格满足原Q正面条件也要求再获用户授权，是额外审批门。E1执行授权及原§8条件分支未取消，采用L2原条件一次Q，不提前实施 | rejected |
| C08 | L2 §2.3 | 新P3唯一prefix正面满足原§4.4/§8才可一次Q、新候选重走原链；UNKNOWN不触发，旧失败不触发，FULL失败禁止Q，无第三候选。E1/E2 | accepted |
| C09 | L1 §3.2；L2 §2.2/3A | 不增加writer插桩，不改regression；插桩诊断收益不足以承担生命周期新资格，且SIGTERM不保证写出。E2/E3 | accepted |
| C10 | L1 §3.2；L2 §3A | 同一具名常量统一process默认、outer声明/执行和test PLAN；沿旧导入路径、不加env/参数；原算子/reason/采样/顺序/清理不变。E3 | accepted |
| C11 | L1 §3.2 | source集合/字节变化数量必然固定为750/三文件、diff仅“三处”不宜硬写成已证事实；常量/导入和必要fixture依赖按实际核，目标三文件、集合预计750。E3/L2 §3A | rejected |
| C12 | L1 §3.2；L2 §3A | 三函数/canonical-lib/producer/comparator/schema/consume与非B1数值不动，b1_build_profile无RSS不改；新source/closure实际展开。冻结689的全部字节不变主张另列C51，不混为本项。E1/E2/E3 | accepted |
| C13 | L1 §3.3；L2 §3B | 声明/执行/spec/reader四层一致有限控制，高于旧阈值/等于新阈值接受、超新阈值拒绝，预算混配和旧literal拒绝；不分配3GiB、不PG/provider。E3 | accepted |
| C14 | L1 §3.3 | 单凭AST Compare存在及重写比较器不足以证明真实执行点生效；AST可辅助，必须增加L2真实生产code object分支/隔离协作者控制。E3 | rejected |
| C15 | L2 §3B | 有限控制实际走原Guardian/inner资源分支，不修改生产模块globals、不另造比较器；保留reason。E3 | accepted |
| C16 | L1 §3.4；L2 §3C | 七域保留原ID/输入集，变更影响精确分类；aggregate变不自动废所有域，包装变重bind，业务输入未变证等价复用。E4 | accepted |
| C17 | L1 §3.4表 | W1/W2/W3仅因aggregate变化就一概全部重跑的表不能代替真实输入交集；依L2规则及E4实际域/反向依赖确定targeted集合。E4 | rejected |
| C18 | L1 §3.4；L2 §3C | 新candidate有界R4原谓词、check_count1/批准inverse及三函数重核；不重开昂贵original8/68/9parts/full finite。E2/E4 | accepted |
| C19 | L1 WP1.3；L2 §3A/C | 旧FROZEN-CANDIDATE/PRIVATE若覆盖变更应新目录绑定，不覆盖旧快照；不能运行整个旧finite/recovery driver替代targeted。E4/当前parser待实施实核 | accepted |
| C20 | L1 §3.5；L2 §3D | FULL-only新reader/schema，旧prefix共享包不改；prefix/supplemental未变逻辑复用新profile/pins。E2/E5 | accepted |
| C21 | L1 §3.5；L2 §3D | A4seal278/final284、61obs/六轮18consume/36tail/full keys相邻配对/00024和00060、每次原关联不减。E5 | accepted |
| C22 | L1 §3.5；L2 §3D | 针对新source及准确matrix/registry/overlay重核schedule，轮次仅注解，不从actual选次数，不改生产proof_validator。E5 | accepted |
| C23 | L1 §3.5 controls；L2 §3D | 目标负控包括seal/final/digest、旧6tail/缺增轮、顺序/配对/短key、中间关联/资源样本/末端与尾后追加；维护外层pins命中目标。E5 | accepted |
| C24 | L2 §3D | 把positive3/negative2解释成必须三个正控/两个负控数量错误；原数字是exit语义，子例覆盖按目标风险，采纳L1及E2定义。E2/E5 | rejected |
| C25 | L1 §3.5；L2 §3D | synthetic positive exit3、negative exit2、driver actual0，仅schema/映射控制，不作生产验收。E2 | accepted |
| C26 | L1 §3.5；L2 §3E | 新v6原生成工具/模板前向复制，outer payload重建，新candidate/source/profile/recipes及真实反向pins；旧包不覆盖。E3/E4 | accepted |
| C27 | L1 §3.5 | 示例JSON路径白名单不能封死实际反向依赖、owner/helper/parser变化；改为完整结构化/逐hunk对账及具名必要差异，不机械拒绝合法新pins。E4实际工具依赖 | rejected |
| C28 | L1 §3.5末尾 | 将旧审计配方完全不改又沿用其硬编码2GiB与新3GiB冲突；原件保留，新版本显式修资源断言并绑定新reader/schema，不能只换SHA。E1/E4 | rejected |
| C29 | L1 §3.5；L2 §3E | 原spec→owner/helper/preflight→package→caller/launch→delivery无环顺序、同PID/topology保持，未来binary/PG/actual delivery阶段绑定，不假造静态输出。E2/E4 | accepted |
| C30 | L2 §3E | ROOT-ENTRY/ACTION-MAP只在复用固定入口不足时作小型冻结argv路由，无驻留parent/额外参数/新业务门；不能由实施者accept-static自授root接受。E2 | accepted |
| C31 | L1 §3.5；L2 §2.2/3E/WP2 | 新lane NONE只描述自身；旧PG未交还和postflight失败通过original_campaign_history只读单列，不伪造交还，不要求先修旧责任。E2/E6 | accepted |
| C32 | L1 §3.6；L2 §3F | 撤回space-input用whole-run增长计R、15.6/21.5/23/25.8GiB新门及必须pack FULL1；唯一公式F_launch−R>=13958643712，原run/scratch守护独立。E4/E7 | accepted |
| C33 | L1 §3.6；L2 §3F | v5三R仅对账，writer/payload/fs适用域/metadata/xattr按新输出逐项核；不沿旧总R、不旧总R下限、不baseline/已物化双扣，postrun增量不漏。E4/E7 | accepted |
| C34 | L1 §3.6 | 新candidate/aggregate长度相同即可自动沿所有metadata行过强；还须serializer/字段/副本/成员/lifecycle和适用原计费方法逐项核。E7/L2 §3F | rejected |
| C35 | L1 §3.6；L2 §3F | 已有archive-policy授权pack新代次，完整流及源exact-set/metadata核验后才回收；不盲删，不覆盖归档根。E6 | accepted |
| C36 | L1 §3.6 S1 | 必做全部13exact和S2即使已足够或有依赖不是必要门；采用L2优先p0-repair、按依赖/实际free逐项，S2可降低run风险，不以数值目标硬阻。E6/E7 | rejected |
| C37 | L2 §3F | 优先p0-repair后其余13候选按需；排除a2/a3、caller-profiles/leaf-oracles活输入及当前11-14原证，不能拿其他历史PG状态阻归档无关目录。E6 | accepted |
| C38 | L1 §3.6 S2；L2 §3F | 必要时按政策归档三个旧preparation批，先物化仍需工具/证明已脱活依赖；核验失败保留源，逐包记录free与收据。E6 | accepted |
| C39 | L2 §3F | FULL1整批至少展开保留到FULL2审计结束，FULL2当次F体现占用，不再计新增R；runtime期间不pack/restore。E2/E7 | accepted |
| C40 | L1 §3.7；L2 §5 | 16GiB宿主/compressor等只作风险信息，不增宿主free-memory门，3GiB不保证FULL通过；不擅停无关用户进程。E1/E6 | accepted |
| C41 | L1 WP1；L2 WP1 Done | 非实施者独立静态审核+root核pins/关键字段，唯一ROOT-DP2-ACCEPTANCE launch_authorized=false；无需额外泛化Oracle或用户确认。E1/E2 | accepted |
| C42 | L1 WP1失败；L2 WP1失败 | 冻结前有限修复targeted控制保留attempt；未知域阻对应资格，不阻其他静态工作；若改业务/三函数/frozen冲突具名报告。E2 | accepted |
| C43 | L1 WP2；L2 WP2 | 每lane重新preflight/源/Python/external/profile/F−R/actualfresh身份，上一批独立接受才下一批prepare/launch，argv来自冻结原caller链不手拼。E2 | accepted |
| C44 | L1 WP2；L2 WP2 | prefix原§7.1完整278/23compile/A2A3/两seal/三AFTER/supplemental、actual三层2/专用reason/outer.error null/RETURNED_UNUSED；不consume。E2 | accepted |
| C45 | L1 WP2；L2 WP2 | 两FULL各自原§7.2全域/actual三层0/exact sets/prior/late/H42/PG/责任及资源/源稳定/清理，加正确61映射；不得拼接。E2/E5 | accepted |
| C46 | L1 WP2；L2 WP2 | 审计只读actual，不重跑producer/evaluator/consume，不补工件；exit0仅完成，ACCEPTED才解锁；root核范围不冒称全量重做。E2 | accepted |
| C47 | L1 WP2失败；L2 WP2失败 | FULL失败即停、不下一批/Q；UNKNOWN不回填；审计映射缺陷前向修正只读重审，改变业务接受谓词须具名冲突处置。E2 | accepted |
| C48 | L1 WP3；L2 WP3 | B1技术release需三批实际独立接受、跨批共同/特有身份对账及精确pins/七域/原义务；更新当前文档、不改产品false语义。E2 | accepted |
| C49 | L1 WP3；L2 WP3 | 旧冻结计划/receipts不改、B2只解锁入口、M1 INCOMPLETE/B1非新增Git milestone，本campaign不Git写。E2/AGENTS及原合同§9 | accepted |
| C50 | L1 risks；L2 risks | 新接受集合明确改变RSS边界及错误私有FULL映射，不声称行为全部不变；经验reserve不变充分保证，归档新inode/ctime不能冒充历史。E1/E5/E6/E7 | accepted |
| C51 | L1 §3.2；L2 §3A | frozen689都是Rust、用户文档修约不触及它且689当前字节全部不变的主张被实际清单反证：design在该集合，恰好1项差异。改用688 exact＋1具名文档例外；1792B追加来自已授权修约，去掉后恢复旧size/SHA。原三函数/canonical-lib/业务谓词不放宽。E1、source_manifest_a4/b1及WP1a实际集合核对，主计划已据此修订 | rejected |

没有因模型身份或lane顺序决定取舍。Q授权、机会消费边界、控制exit语义、reserve门及入口实现大小均已显式处理；实际尚未完成的源码/包/控制/运行数据以主计划清单跟踪，不冒称本对账完成即B1达成。

## 当前执行分工

WP1a由pair session `F9F5DED5-0F77-40D9-A16F-1C0C714FBA6E`独占三个源码文件和campaign `source-qualification/`；WP1b由pair session `EBBC4808-C97B-4F33-81A4-B5D04B9C7833`独占 `dp2-v6/`私有FULL/包/reserve，不改源码。WP1b最终冻结依赖WP1a的最终身份与资格，不能绑定中途字节。root拥有主计划/本对账/可变进度及独立接受；两实施者均无生产或自授接受权。WP2和WP3待实际门槛成立后逐项委派。
