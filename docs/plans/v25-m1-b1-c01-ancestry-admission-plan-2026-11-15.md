# C01 祖先可见性准入及替代资格 — 2026-11-15

**Oracle reconciliation**：group `82C3542A-B372-4B09-9041-86850F2A5258`，2/2 completed；L1 claude-opus-5-5 / `new-chat-867FC1`，L2 gpt-6-astra-fast-xhigh / `new-chat-oracle-2-65D3CF`。两路及End-of-group均已完整读取。当前worktree导出 `prompt-exports/oracle-plan-2026-11-15-001555-new-chat-867fc1-2d3f.md`，40392B / SHA256 `a7e673faec1417b9e4344f24ea4320ca143e2874f81d3398414cfbc3a351a451`。两路总体支持前向修约，具体规则存在分歧，不能称全部一致。

## 已核事实、权威与停止线

本计划接续 `v25-m1-b1-c01-carrier-recovery-plan-2026-11-14.md`。原FULL1仍失败，不续跑、不退款、不拼片段。完整已接受fresh278精确复用；替代FULL1及FULL2未启动。source750/closure46、业务/proof/PG/cleanup、生产owner/Guardian完整身份及所有预算不变。owned/inner RSS仍3221225472B。M1 INCOMPLETE，不Git/main。

当前qualification-01为**FAILED_UNQUALIFIED_STOP_NO_RETRY**；submit原生actual1，PID1 proc_pidinfo返回bytes0/errnoEPERM，失败在START参数求值，bootstrap0。没有实际hostcancel、child7、owner17或cleanup通过；不以零bootstrap自退机会，也不将其解释为旧FULL1原因。独立收据12809B / `96afbc137b43b6fd47d95d42a1bca87317e4464122b759572941c52214e40b20`，root核24直接pins；root失败处置1265B / `352eb7b7b16e21f2c94d0e33d9c5a260f7d5c0b5177abd8aa241599520cbdc6f`。事实权威为 `docs/reviews/v25-m1-b1-c01-carrier-qualification-failure-facts-2026-11-14.md`。

root依据用户持续“按Oracle修订并执行”授权推进下列前置工作。技术建议不是Oracle自授权。**现在只授权私有静态delta、生产调用点只读排查及两上下文有限只读准入；不授权bootstrap或新的资格调用。** 只有准入、排查、独立静态/root接受全部满足后，root才独占签发一次 `C01-CARRIER-QUALIFICATION-REPLACEMENT-02` 权威和单独release。旧失败机会不退款；生产机会增量0。替代资格再失败或UNKNOWN则停止，不设第三次，不自动换机制；届时需用户新的指令。

## 分歧裁决及精确合同

选L2的固定 `/bin/ps` + `/usr/sbin/sysctl -n kern.boottime` 系统anchor；它只证明同一启动中的PID1系统边界，不提供、填造或替代native birth。先实测接口可见性；不采用kinfo、sudo、其他domain或备用接口。固定LC_ALL=C、有限超时、完整argv/env/实际exit/raw、绝对程序解析身份/SHA均落盘。

保留严格identity(pid)的完整原生成功合同。新增私有AncestryEvidenceV2：subject完整原生身份、每一步原始returned_bytes/errno/有效性、全部可读原生祖先，以及NATIVE_PID0或SYSTEM_PID1_ANCHOR二选一终点。失败也保存部分链后拒绝。最多64节点、环/不完整结构/僵尸/PID冲突/非PID1任意失败一律拒绝。只有对PID1的bytes0/EPERM，且由**subject或最后完整节点**的实测ppid=1边到达，才可用系统anchor；不假定owner的ppid=1。subject完整且ppid=1时，允许祖先列表为空、第一步即PID1 EPERM；禁止无subject/无真实边的裸PID1起步。

anchor要求ps actual0且恰一行，pid1/ppid0/uid0/非僵尸，comm仅/sbin/launchd或launchd；pgid记实测值。boottime actual0，有效sec/usec；前后夹取的系统身份相关字段、boot均相同。每次collector固定前后两次原生链且逐项exact，固定ps交叉核可读节点pid/ppid/pgid/uid；不反复采样求一致。START/PRE/POST/TERMINAL同boot。任何字段缺失或冲突停止，不泛化吞EPERM，不把status0零初始化称僵尸。

target和observer本身必须完整原生身份、受控uid501。owner完整身份及祖先证据在PRE/POST exact，原SID/argv/cwd/env/fd约束和三次≥0.5s采样保留。owner祖先不得包含target或observer的PID；observer自己及其祖先不得含target PID。同PID即冲突，不能用birth不同合理化通过。**允许共同高层祖先**，不能要求两条祖先集合完全不交；独立性还须真实hostcancel及取消后root观察。可读的系统祖先保留完整原生记录，不额外要求所有祖先uid501。

submit、observer-own、owner-PRE/POST、checker/terminal的所有消费者原子更新同一V2合同。job内不调用系统祖先walker；保留adapter/toy对自身及受管child的必要完整原生检查和真实wait/reap。不能按L1“仅self”字面删除现有child身份检查。所有原生产检查保持原样。

## 全部实质主张处置

E1=当前独立实际失败报告/receipt及24pins；E2=已核setup02 COMMON/TARGET语义和原生traceback；E3=所选m1_b1_outer.py原完整owner身份比较；E4=用户持续授权及原恢复边界。accepted表示采用要求，未实测宿主事实另标unresolved。

| ID/来源 | 主张、核证与处置理由 | disposition |
|---|---|---|
| L1 N01；L2§2 | 两次失败分列，不能互推cause。E1/E3 | accepted |
| L1 N02 | toy全祖先可读的前置假设失败，不是carrier行为或生产Guardian事实。E1/E2 | accepted |
| L1 N03；L2 D05部分 | 不泛化吞EPERM、不只修submit；所有walk消费者同改。E2三处依赖 | accepted |
| L1 N04；L2 D05部分 | 不伪造PID1 birth，不拿boottime充birth。E1无native PID1结构 | accepted |
| L1 N05；L2 D09 | 无提权、domain/nohup/setsid/新驻留monitor/生产或预算改动。E3/E4 | accepted |
| L1 N06 | 使用仅boot-session UUID+boottime的anchor作为本次选定实现。与L2具体方案冲突，选有PID1系统记录的L2，不加备用分支 | rejected |
| L1 N08 | 把boot-session UUID列为必须字段。当前选L2固定ps+boottime，不引入另一准入依赖；同boot要求保留 | rejected |
| L1 N07；L2§3 | 不引入kinfo备用接口；只用选定固定系统接口。E4范围 | accepted |
| L1 N09 | 因ps无微秒birth而拒绝其作任何补证。anchor不提供birth，精度理由不适用于本合同 | rejected |
| L1 N10；L1§3.2 | 要求owner祖先与target/observer全部祖先集合完全不交。会错误拒绝合法共同祖先；选L2按主体PID排除和真实取消 | rejected |
| L1 N11 | 环/超长/非1失败/边缺失/boot变化/链漂移必须拒绝。E2、固定准入合同 | accepted |
| L1§3.1/3.3附加 | 无条件拒绝walk第一步PID1且要求祖先chain非空。完整subject实测ppid1可提供真实边，选subject-aware合同 | rejected |
| L1§3.2附加 | 所有可读祖先uid必须501。只对受控主体要求501，系统祖先完整原证可保留；不增加无依据约束 | rejected |
| L1 N12；L2 D03部分 | 所有walker/消费者统一V2、不遗留旧全链native假设。E2 | accepted |
| L1 N13 | 生产调用点静态排查；解析每个目标PID而非grep出现parent就拒绝。合法Guardian→owner查询必须保留。清查owner上游/非受控不可读目标 | accepted |
| L1 N13事实；L2 D03事实 | 冻结生产路径实际是否无新的不可见目标、接口是否兼容，目前未核 | unresolved |
| L1 N14；L2§3准入 | 两上下文同后端、同collector只读准入，不bootstrap/cancel/adapter/toy/PG/provider | accepted |
| L1 N15；L2 D04 | 在前置接受后root显式增加一次具名replacement qualification；不退款、不加生产机会。E4 | accepted |
| L1 N16；L2§3 | 用新的专用target，probe和submit同会话；旧target不复用 | accepted |
| L1 N17；L2 D10 | 替代失败或UNKNOWN停止，无第三次、无自动其他接口或机制 | accepted |
| L1 N18 | probe不耗资格；纯工具缺陷可前向修复留证，宿主事实不能重探求绿 | accepted |
| L1 N19字面 | job代码只能identity(self)，禁止已有child查询。会删掉必要受控child检查；拒绝字面规则 | rejected |
| L1 N19目的 | job不查询不可见系统祖先，root observer取owner祖先，保留自身/受管child原生身份 | accepted |
| L1 N20 | 每步及失败部分链落盘、按errno分类，原生结构无效时不误称zombie。E1/E2 | accepted |
| L1 N21；L2 D06 | 180s/READY30、同PID exec、真实cancel、三次0.5s、真实wait7/关联actual17/无残留stopped-only移除不变 | accepted |
| L1 N22 | 精确复用setup02不变静态域，独立只审delta。E4 | accepted |
| L1 N23 | 不增加资格直接上生产的建议予以拒绝；未验证载体不得消耗生产机会 | accepted |
| L1 N24；L2 D08 | 资格接受后才私有包/reserve/独立delta，完整替代FULL1接受才FULL2，B1三批合取；旧已接受域不重跑 | accepted |
| L2 D01 | native节点与独立系统anchor分开表达；不替代生产identity。E3 | accepted |
| L2 D02 | 固定ps+boottime、仅PID1精确EPERM；原始证据及boot前后相同，真实ppid边。当前选定方案 | accepted |
| L2 D03宿主事实 | 固定系统字段/两上下文可见性/全部消费者适配实际是否满足，须实际准入 | unresolved |
| L2 D05其余 | 零bootstrap不退款、不复用旧claim/资格目录、不把未知当成功。E1/E4 | accepted |
| L2 D07 | 跨取消、独立性、真实终态等必须实际证明 | accepted |
| L2 D07实际事实 | 当前无任何取消隔离、toy wait7/actual17/清理通过原证 | unresolved |
| L2 D10接口选择 | 固定接口失败不临时换接口/解释，无第三资格 | accepted |
| L1§3.6消费点；L2§3消费点 | 选更保守L2：root首次派发冻结submit前独占invocation-intent即消耗；派发失败或UNKNOWN/0bootstrap不退。不采用“调用已发生才耗”的晚消费点 | accepted |
| L1/L2路径、名字与顺序差异 | 选L2具名机会与新q02固定label/目录，root authority在全部前置接受后才签；probe共享collector代码先实现并静态接受，宿主准入后封存最终setup03，避免循环前置 | accepted |
| L1/L2不确定性 | EPERM的底层系统策略原因、未来job拓扑/隔离不可从当前失败或只读准入推出；须实际控制 | unresolved |

## 三工作项与完成条件

1. **私有collector/probe准备、只读生产排查与双上下文准入**。producer只在新`ancestry-delta-02/`和`carrier/sealed-setup-03`准备helper/probe（不启动job），89FD在独立目录作生产目标PID排查及probe静态接受；root再建新专用target，在该target和root观察上下文各运行一次同源probe。probe保存固定系统接口的完整原证、两次固定夹取及全部失败步；正常退出。固定新job目标`gui/501/org.pgagent.c01.carrier.q02.20261115.96afbc137b43`，只读准入记录实际label缺席。**Done when**：两上下文准入SATISFIABLE，生产调用点目标排查CLEAR、所有walker/消费者及job身份查询已列明；独立/root接受。宿主事实不满足则停止；缺陷修复与宿主事实分开，不重探求绿。
2. **setup03原子delta封存、独立接受、一次具名替代资格**。准入后封存全部helper/submit/observer/checker/pins/配置及静态控制，保留CS01/CS02和原终态谓词。独立静态/root接受后root新签replacement authority（绑定失败、Oracle、准入、scan、seal、target），独占intent后release/唯一submit。**Done when**：真实hostcancel、PRE/POST三样本/全部身份及祖先条件、真实childwait7、launchd关联actual17、GONE/空组/停止移除均独立/root接受。任何失败或UNKNOWN，保留并停止，不能第三次。
3. **接回原生产链**。新私有包定向pins/reserve，保留原I12 `base.parents[6]`路径深度；独立delta/root静态接受后另发仅替代FULL1 dispatch。完整73项/schema/supplemental/I12/root接受后才prepare FULL2。**Done when**：原prefix+完整替代FULL1+完整FULL2满足原B1合取并更新release工件；否则B1仍未release。容量F−R≥13958643712B及运行期预算原样。

## root 执行清单

- [x] 89FD实际失败收据及24pins核验、root失败处置封存。
- [x] 本轮Oracle两路完整读取、全部实质主张及分歧对账。
- [x] collector/probe静态交接、生产调用点排查。生产目标语义扫描已CLEAR（限定静态范围）：`independent-production-parent-scan-89fd-01/PRODUCTION-PARENT-SCAN-RECEIPT.json`3100B / `b8f142df8fbfdaaf657fa38cba1aff8f9bdba1bd5726bfefe73f7de5d23704d7`，root核receipt及5直接pins并spot-check Guardian:600–601/649–652、adapter:36。四个旧walker调用点/消费者已列全，job侧adapter必须移除系统祖先遍历，保留自身/受管child检查。collector/probe已静态交接：PROBE-SEAL6118B / `0431d64cafce8bfa67c8d9e4473a67e841a7c564b114eb7bb543f577426ac47c`；COLLECTOR-SEAL1262B / `a4f755f80e8f8bbe194787ec2b9f9f8cb0580499eb36a248d861d2e624eda195`；DELIVERY-SEAL1445B / `aca7d352776258e0fea88d1adc9150c3ef9964017d9260e087be8282adcf2f47`。root核probe直接pins/modes；89FD静态收据9526B / `6a3954bc977611d2360537ff933cb703d27d1999b78cf6373da499e013e7fe20`为REJECTED，仅AP01：stat/raw输出哈希误入身份稳定比较。root已派FFD仅修稳定投影及必要反向pins，原始证据/每样本非僵尸/真正身份与boot漂移拒绝保持，离线pair仍仅provisional。旧source/seal/review保留；AP01修订已交`ancestry-delta-02/ap01-revision-01`，PROBE-SEAL7071B / `47a06230865733f34cfc2e7cc832f15a25f2f1750d6c81d768374ab643d0eeec`，COLLECTOR-SEAL1426B / `53c138e020bc1ad68d83ca69dbe2803f0bbb45b895ee0d64052da85c7119d8bf`。root已核直接pins/modes，89FD仅复审AP01及必要引用。root真实观察context来源已封存1416B / `369412ee0ebd7fb85d92d6390eed556c6cc96da447b124a730231925e83a07c4`。实际probe未运行；宿主可见性、setup03、实际资格均未接受。
- [x] probe独立静态接受、两上下文一次有限准入与root接受。AP01修订独立静态已接受：7156B / `b94f38bdad51d34f9bcec7dc897c907a733fa7caf29360dd90b9554e2158f795`；root静态接受2518B / `95a33b42ab33ec93851290521dd1e07da1c7d0ad370876f1bcd77b2ac047a35e`。新专用target `E7B268D6-31CC-414D-AFF0-C48C72B73554`，readonly release1271B / `072e8ebfedce47ba828a76385bfcb27032ac7831520126cbe2e60f94d09e37ea`。两角色各实际运行一次，target结果18275B / `3f1800080eaa43ed820db28b31941af2679abb1f30ae1c24efc80648db9335a1`、observer结果18376B / `6025cb38c84f95beff9edcbd3fef55a33c2ecef87f6b59e40b11cd23d38f4b6f`；离线pair实际0，1584B / `301048d3b2caa72080d338bc7bcce01d5802333159fcda60262079627812b2fa`。root观察/离线pair原生call/output已封存2529B / `674b88d7fcb38aad4765b7987cc835301481362a52b6d02e4ec0ea63badb77d5`；89FD实际接受`ACTUAL-ADMISSION-RECEIPT.json`13415B / `3bcb94e7878c7b04cae8aa0de5f71cc2c3f5f20abbda8c33d028c667f0f929b4`：SATISFIABLE / ACCEPTED_FOR_SETUP03_PREPARATION，原生target/observer/pair均actual0，16native buffers/16reader结果及host joins已核，无FAIL/UNKNOWN。root核19直接pins并签`ROOT-ANCESTRY-ADMISSION-ACCEPTANCE.json`2723B / `f7c45b7b6c2c9af0cb88d29efd33fd9a7772ad0ac6779264a61038c67183ae10`。未接受载体资格，未启动任何job。
- [x] setup03完整独立/root静态接受；root签具名替代权威。以下为初版准备历史，最终接受与权威见文末。FFD029D8已接续静态集成，必须精确复用已接受collector/IO，原子迁移所有V2消费者，移除job-side系统walker并保留受管身份/wait；只交封存工具及runtime权威模板，不运行资格、不自签root权威。原r9作者EBBC4808的只读接口核查已完成：`frozen-foreground-interface-ebbc-01/RECEIPT.json`11119B / `2e6c16455fca1b1badb4f36623631383bf0f909b430e64ac674359b5eaa74f91`，root核30文件pins并签`ROOT-FOREGROUND-INTERFACE-PRECHECK.json`1198B / `0ceab8eb0befc98fb70e6c0f9c9ef40cbb29d6a072fdb108517497e8b25657d9`，状态CLEAR_WITH_NECESSARY_PATH_PINS。原foreground actual0谓词可表达launchd来源，但正常delivery顶层terminal及独立formal审计仍须实现真实label/run/同PID原证绑定；不能伪造native-session退出、不能向owner completion封闭键集加字段，Guardian/worker原wait来源不变。后续新包需闭合必要路径/pins并保留I12 `base.parents[6]`深度。该前置仅接口可行性接受，不是实际delivery绑定、资格或生产接受；结果已交FFD纳入静态交接。
- [ ] 唯一替代资格独立/root实际接受。

setup03静态交接已收取（尚未接受）：`carrier/sealed-setup-03/SETUP-SEAL.json`16209B / `8694a125ce0a3a3d8db6ba294375e4f0af69aae361bda52a19fe8ac7fc4656a1`；`DELIVERY-SEAL.json`1582B / `98f7fb939e3a3b51539103120c6e6a828da4130be2f23eb95b2a9204cc3f7e0e`。root核32静态文件+15输入pins及0600、四个调用点清单；已交89FD在`independent-setup03-static-89fd-01/`定向独立复审。qualification-02仍为空预留runtime，authority/intent/release均未签发，未消耗replacement机会。
- [ ] 原恢复计划的私有包delta、替代FULL1、FULL2及B1 release。

## setup03 实现评审与定向修订（尚未接受）

**Oracle reconciliation**：实现review group `7423BCA5-7A3A-4916-82CE-8A024B61B53A`，1/2 completed；Astra `new-chat-oracle-2-1F7DDC`完成，Opus `new-chat-15E4E6`未返回内容。首轮因ignored路径残留selection在provider前中止，完整替换selection后只重试一次；不将失败lane视为同意，不再调用Oracle复审。完成的lane及End-of-group已读全。导出`oracle-review-2026-11-15-015602-new-chat-15e4e6-d2a8.md`7316B / `fe0dfb76565550a902ba02a28dbe3737e2b20220471b1c3ea039a39a6aeb031e`。

89FD独立静态收据`independent-setup03-static-89fd-01/STATIC-REVIEW-RECEIPT.json`11138B / `6dfa38dde289ea9c6ae50b196fcbdb356ae0971ef2362f203e950d26989a7802`为REJECTED（WI2-01），其余指定域通过；root核20直接pins并对照原setup02/03实际源码。root处置`ROOT-SETUP03-STATIC-REVIEW-DISPOSITION.json`4953B / `df4c3611b98d479e52d8d3d12387ebbb484bcd198f4cffc8e385707e48372bbc`完整保存主张对账：

| ID / 来源 | 已核证据、处置及理由 | disposition |
|---|---|---|
| R1 / Oracle2 finding1 | COMMON.operation更新函数自身globals；observer的runpy全局复制保留None，cleanup/remove_failed读取None/1e9会崩溃。改用COMMON getter并做保留真实命名空间分离的注入控制。 | accepted |
| R2 / Oracle2 finding2 | setup03新增PRE30，原setup02 series为135；READY30是独立门。恢复PRE135及协议，READY30/arm100/cancel120/总180不变。 | accepted |
| R3 / Oracle2 finding3 | positive remove在查询前检查178，随后固定4s查询可使bootout越180；需查询/GONE后、变更前再检查剩余预算，查询/bootout/absence均受同一deadline限制。 | accepted |
| R4 / 89FD WI2-01 | cleanup在信号循环后才查6s；注入反例5.9s开始、6.4s仍发模拟KILL。每次identity/signal/sleep前后检查、sleep限remaining，保留失败和原身份防重用。 | accepted |
| R5 / Oracle2、89FD共享V2/AP01域 | 共享source与全部消费者pins/清单已静态核；本次不分叉或改collector。 | accepted |
| R6 / Oracle2、89FD adapter域 | 系统walker移除，self/受管child/wait及同PIDexec保留，生产Guardian不变。 | accepted |
| R7 / Oracle2、89FD权威链域 | ROOT-STAGE及模板为seal→authority→intent→release前向链，不依赖未来hash。 | accepted |
| R8 / Oracle2、89FD真实待证 | 真实host/native joins、actualcancel/child7/owner17/GONE未发生；静态不能闭合。 | unresolved |
| R9 / Oracle2、89FD WI3边界 | normal delivery真实foreground0绑定是后续生产关，非本次资格静态缺陷；接口可表达性精确复用。 | accepted |
| R10 / Oracle2 Request changes、89FD REJECTED | R1–R4须前向定向修复再独立/root接受，当前不发资格。 | accepted |

FFD已接定向修订：仅新`carrier/sealed-setup-03-deadline-01/`及必要反向pins/模板/命令/纯注入控制，保留setup03与所有旧审计；仍同一qualification-02 runtime/QID/target/label。没有新增资格、没有签authority/intent/release、没有消耗replacement机会。修订后交89FD只审上述delta及必要pins，不重新泛化规划或重探宿主。

补充R11（root定向核验，accepted）：`ROOT-STAGE.authority_value`对旧scope的`oracle_export`调用通用private `checked→raw`，但该Oracle原导出实际0644，故签authority时会确定失败。root已实核40392B / `a7e673faec1417b9e4344f24ea4320ca143e2874f81d3398414cfbc3a351a451`与scope tuple exact。FFD须仅补必要来源join：保留原export权限/旧scope，通用raw仍0600；封存同字节0600私有副本并保留原始来源pin映射，authority消费privatecopy且明确保留原Oracle出处，纯静态覆盖完整authority构造。新review导出只作审查出处，不误加入运行时私有读取集合。此前静态封存失败留证；没有执行authority/intent或资格，机会仍未耗。此补充不是新资格或新宿主准入。producer已选择前向`carrier/sealed-setup-03-deadline-02/`封存最终修订，并保留deadline-01全部原件；`02`仅是静态修订版本，实际runtime/QID仍为原定qualification-02。最终修订已交：SETUP-SEAL21114B / `c0a9511df13ceaded30da9d738061518447c00f0f051f22b6aae2a517dfb0ad3`，DELIVERY-SEAL2037B / `fc894e5134eb27679e0a6fa605c38243ecc619a17007fc53c0168b89fb6567b9`；root已核38静态+20输入pins、0600、原定空runtime。R1–R4定向控制和R11完整最终seal authority分支的内存控制通过；无真实签发。已交89FD在`independent-setup03-deadline-89fd-02/`复审这些delta及必要pins，初交时尚未独立/root接受；后续接受见下文。

最终独立静态已接受：`independent-setup03-deadline-89fd-02/STATIC-REVIEW-RECEIPT.json`17298B / `0cd6b4c7d9ee21bea0267a407ad6b2e0ccff6a3ebed2196596bc0dbf7b968b6f`，27项deadline控制及完整最终seal authority分支actual0。root核32收据直接pins并签`ROOT-SETUP03-DEADLINE02-STATIC-ACCEPTANCE.json`2368B / `f3e792102b18090ba4b6961e24186ab5baf0548811719a1fb30b9ad6730b6f31`。冻结issuer随后真实actual0签发`ROOT-REPLACEMENT-QUALIFICATION-AUTHORITY-02.json`5980B / `532ade6c28a2c72a9998dffe59fd17181166054ce723b44a53a05c9792858a97`。仅新增原定一次replacement资格，生产增量0；签权威当时尚未消费，随后实际控制结果如下。

## replacement qualification-02 实际失败（停止，无第三次）

root随后只执行一次consume，原生actual0 / chunk `d09c4f`，独占intent1652B / `603d9d139ea470fd9be39d1cda779b3c1649091020c16cbf3e88f10804831a22`，release1393B / `dc8c3796c3ceb1f5f30c9b812c843d84867595bb6b4dd87e0fbda6d419d5e6f6`。该次replacement机会已耗，不因0bootstrap退款。原定E7目标只派发一次冻结submit，实际exit1 / chunk `4ef8af`，失败栈`submit → collect_v2 → load_v2:232`，错误`same accepted boot/system boundary`。root PRE原生session22490先返回运行中（chunk`a66bdb`），同session后续actual1（`474210`），因已存失败而停止；没有将运行中当作actual0。

root定向核对：CONFIG准入boot为`{sec:1794562819,usec:418814}`，本次`ancestry/submit-target/0036-ANCESTRY.json`为`{sec:1794562819,usec:355687}`，相差−63127µs；PID1稳定身份投影相同。当前失败比较的是解析后的boot/identity，而非stat/rawhash。不能单据此推断机器重启、NTP、owner死亡或内存触发。没有START/bootstrap intent/adapter/READY，未进行真实hostcancel或childwait7/owner17；正向流程停止，未猜PID或运行cleanup。89FD独立失败事实审计已完成：`independent-qualification02-failure-89fd-01/FAILURE-RECEIPT.json`16595B / `78f94e4995fce409934649d0d9b89dbd13324ac93aa5b4100fe0732f6f2b9d09`，结论FAILED_UNQUALIFIED_STOP_NO_RETRY。原始sysctl前后确为355687，完整原生call/output/create/dispatch joins及源码实际分支确认0bootstrap；唯一失败后label查询actual113、stdout空、固定label不存在。该查询不等于owned cleanup/GONE/空组通过，未创建受管owner/child身份，未查询猜测PID或运行cleanup。root核31直接pins，接受失败事实并签`ROOT-QUALIFICATION02-FAILURE-DISPOSITION.json`2956B / `6a392854052fb8b2f3fc540a8b43fdfaccd46b823172158190863aff6ac79567`；这不是资格接受。公开事实见`docs/reviews/v25-m1-b1-c01-qualification02-failure-facts-2026-11-15.md`。

**qualification-02 结束时停止线已触发（此后用户新增授权见下）**：机会已耗且不退款；不得自动修boot规则、重探、换接口或签发第三资格，后续须用户新的指令。可供下一次裁决的问题仅为跨时段boot tuple精确相等合同及新的验证边界；当前不将其视为已修订/已授权。替代FULL1/FULL2未启动，生产机会未因本次资格增加或消耗，已接受fresh278及旧FULL1失败保持原状。B1仍未release，M1 INCOMPLETE，不Git/main。

## 用户新增持续推进授权

用户随后明确授权：「我授权你继续推进直到B1通过」。该新指令解除qualification-02失败后必须另行等待的停止线，授权协调者继续调查、经Oracle裁决修订合同、实施及安排必要后续验证；不追溯改变旧失败、退款或把UNKNOWN转绿。后续每次真实验证仍需明确revision、独立/root接受、具名机会及原证，避免对同一未修复原因盲目重复。生产3GiB、source750/closure46、Guardian完整受管身份、FULL批次顺序和B1原接受谓词保持。当前先核证Darwin boot字段语义，并基于qualification-02真实失败请Oracle裁决最小修订和准入/资格/生产接续路线。
