# B1 boot-session 修约及持续收尾 — 2026-11-15

用户新指令：**「我授权你继续推进直到B1通过」**。本计划接续 ancestry-admission 计划的q02失败处置；解除该次失败后必须等待新指令的停止线，不追溯退款或改变任何失败。每次真实调用仍单独具名、消费并审计；同一未修复原因或UNKNOWN不构成重试依据。M1 INCOMPLETE，本任务只到B1，不进入B2、不Git/main。

**Oracle reconciliation**：group `DC11C5E0-3215-47F3-A646-C05C16606255`，1/2完成。Astra `new-chat-oracle-2-AB8FAC`完成；Opus `new-chat-55E30B`因provider content_filter未完成，无技术意见可采纳。导出31468B / `497a83307c1408c9c2daa66990d955044cf40b6a543f20e1fd40ccd048bcc5f1`，两路和End-of-group已读全。文件`prompt-exports/oracle-plan-2026-11-15-081009-new-chat-55e30b-c26f.md`。以下逐项处置完成lane全部实质主张；没有把失败lane视为同意。

恢复私有根R=`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/`。root新scope `R/ROOT-BOOTSESSION-CONTRACT-SCOPE-03.json`3306B / `dee989e77fc43ed2b0ca1362fde9d5ec0e1a90daa0ea93d78dd4a8bedbd37f3e`，先准静态和接受后的只读准入，**不准job/生产**。新合同`C01-BOOTSESSION-UUID-REVISION-01`，计划资格`C01-CARRIER-QUALIFICATION-REPLACEMENT-03`，固定target `gui/501/org.pgagent.c01.carrier.q03.20261115.78f94e4995fc`。

## 证据与裁决

E1：q02独立失败16595B / `78f94e4995fce409934649d0d9b89dbd13324ac93aa5b4100fe0732f6f2b9d09`及root失败处置2956B / `6a392854052fb8b2f3fc540a8b43fdfaccd46b823172158190863aff6ac79567`。实际boot.usec 418814→355687，变化原因UNKNOWN，0bootstrap，无hostcancel，机会已耗。

E2：Apple官方XNU固定commit `f6217f891ac0bb64f3d375211650a4c1ff8ca1ea`；root核`clock.c:718–799`壁钟step调整boottime、`kern_sysctl.c:2921`只读UUID、`IOPMrootDomain.cpp:4165`启动初始化及`IOPM.h:236`boot→shutdown/跨sleep稳定说明。摘录`R/boot-contract-recovery-03/XNU-BOOT-SEMANTICS.txt`6881B / `4efb9ca124ae9b498f870684fc733694f094bde2dba8687ebe3dbeae8ac7b611`。源码语义不证明当前宿主构建/可读性，也不回推E1原因。

E3：已接受setup03-deadline02、原共享V2源码和原始reader；当前root有精确source快照122478B / `c3053dcf080282068a08afc766e6710961af8fe235c95e01499f1897518bfebd`。E4：用户持续推进新授权。E5：原FULL/prefix接受与foreground接口预检。

| ID / 来源 | 实质主张、已核依据及处置 | disposition |
|---|---|---|
| U01 / L2§2 | boottime受calendar step调整，不能用秒级/容差或仅删跨准入比较修复；E1/E2。 | accepted |
| U02 / L2§2/5 | UUID当前宿主接口可用性、双上下文一致性尚无实际证据；E2非宿主实测。 | resolved：实际双上下文准入通过，见进度 |
| U03 / L2§3.2 | 固定sysctl bootsessionuuid，沿用程序pins/env/cwd/剩余预算/raw/actualexit，不引入shell/备用接口；E2/E3。 | accepted |
| U04 / L2§3.2 | 严格ASCII 8-4-4-4-12非nil，大小写规范化，最多末LF，不强加版本位，错误/timeout/stderr拒绝；明确可注入合同。 | accepted |
| U05 / L2§3.2–3.3 | V3保留有效boottime原观察，全部跨观察稳定键/anchor/关系比较只用UUID+系统身份；同一观察raw→解析副本仍exact；E1/E2/E3。 | accepted |
| U06 / L2§3.2 | 每collector固定前后UUID/ps/boottime及两链两次节点ps，8系统命令，不重采求绿，失败部分证据保留；E3现有两遍结构。 | accepted |
| U07 / L2§3.3 | probe/pair/config/COMMON/submit/observer/PREPOST/terminal/check/失败路径原子迁移，V3拒V2，新admission_boundary必填；E3多层消费路径。 | accepted |
| U08 / L2§3.4 | UUID不是PID1 birth/进程连续存活；主体native完整、严格PID1 EPERM真实边、直接ppid1/共同高祖允许、PID冲突/其他错误拒绝全保留；E3原合同。 | accepted |
| U09 / L2§3.4 | job不walk系统，self/child/wait/同PIDexec不变；COMMON deadline getter与terminal最后活体POST路径保留；E3既有接受。 | accepted |
| U10 / L2§3.5 | 共享层seal→probe静态接受→新target/release→两角色各45s一次probe→pair/89FD/root接受→最终setup，无环且不补旧UUID；E3/E4。 | accepted |
| U11 / L2§3.5 | 未变生产scan/native/ps/CS/deadline域精确复用，新UUID/投影/消费者新审；fresh278不重跑，旧19229/source750不重hash；E3/E5。 | accepted |
| U12 / L2§3.6 | 新scope及authority/intent/release v2，具名q03；序号third字段换further=false；issuer读新scope，0600新裁决副本保留原来源；E3/E4。 | accepted |
| U13 / L2§3.6 | 每次intent消费不可退款；持续授权允许失败后调查/定向修订，但下一真实调用须新revision/反例控制/独立root接受/具名一次权威，不预发q04不盲试；E4。 | accepted |
| U14 / L2§3.7 | READY30/PREPOSTfinish135/arm100/cancel120/terminal175/total180/cleanup6/removefailed12及真实hostcancel/wait7/17/GONE/空组/stopped-only不变；E3。 | accepted |
| U15 / L2§3.7 | q02 submit约intent+27.98s，派发准备必须在consume前，不能靠重置时钟；E1原生时间证据须按新实际再核。 | accepted |
| U16 / L2§3.8 | 有限九组控制覆盖UUID格式/可变boottime/真漂移/native/全部consumer/partialraw/deadline/authority/派发闭包；原不变27控制可复用，测试不能冒充实际资格。 | accepted |
| U17 / L2§3.9 | q03后才新生产包闭包、独立foreground0顶层terminal/formal审计、owner completion闭键集/Guardian worker真实wait不变；E5接口可表达性不等于已实现。 | accepted |
| U18 / L2§3.9 | 同级包布局、I12 parents[6]实际根核验、新增未物化reserve重新计费、F−R≥13958643712及3GiB不变；E5原接受。 | accepted |
| U19 / L2§3.9 | 生产生成器/reader/schema依manifest唯一解析并记录PRODUCTION-DELTA-MAP，不凭报告猜文件；实际绑定仍缺；E5/附件范围。 | unresolved |
| U20 / L2§3.9/6 | prefix复用→完整替代FULL1独立root接受→FULL2→原B1合取release；各原73项/284commands等全部义务；不增生产机会。 | accepted |
| U21 / L2§4/5 | 新目录V3隔离旧V2/失败原件，新probe/setup不反向pin未来结果，不原地迁移冻结工件；新接口失败不得临时fallback。 | accepted |
| U22 / L2§5/6 | 实际UUID/取消隔离/退出/生产绑定/FULL合取未证，当前B1不通过；持续推进不能代替这些事实。 | unresolved |

## 三工作项

1. **V3共享合同与准入（中）**。D=`R/ancestry-delta-03/boot-session-v1/`。producer仅静态collector/IO/probe/pair/有限控制及全部消费者映射；独立接受后root建新专用target并两上下文各运行一次45s no-job probe，独立/root接受。Done：新接口/新boundary实际SATISFIABLE，无job。
2. **setup04与q03资格**。S=`R/carrier/sealed-setup-04/`，Q=`R/carrier/qualification-03/`；全部消费者/模板/权限/时限/原生证据协议一次闭合，独立/root静态接受，root具名authority→intent→release→唯一实际取消控制。Done：原hostcancel/身份/wait7/actual17/GONE/移除/真实退出链全部独立/root接受。
3. **生产闭包与B1**。资格接受后新同级私有FULL包及foreground来源绑定/reserve/路径闭包接受，完整替代FULL1通过后FULL2；合取原prefix和两FULL签B1 release并更新收尾工件。Done：原B1全部义务真通过；否则准确保留当前状态继续证据驱动修复。

## 进度

- [x] 用户新增授权、q02失败、XNU语义核证及Oracle逐项对账。
- [x] root仅静态/准入scope签发；job及生产未放行。
- [x] V3共享层静态交付、89FD/root接受（共享层保持V1；探针入口使用下述EP01已接受V2）。producer已交D下COLLECTOR-SEAL1662B / `8527ce3aa4ae156307c9d2bd86da25e4941631204ed7ed7e561f0d9b7c7bc56c`、PROBE-SEAL11796B / `b51a5d9b1eddd2e1993e9e03f7e9336cbf7e5e243729f5eba9e887be89477e45`、DELIVERY-SEAL2665B / `4f25dbe7aedd6e6f70178ee6b39686e2e7481fe5c000bd431102ef19db65480b`，90项注入控制报告通过；root核三seal直接pins3/33/7。89FD初审已接受：STATIC-RECEIPT11854B / `0793a0b580f1ccda48ab9e2acbffbc109eb236301b01198093de35aa0d99fb23`，root核29直接pins并签ROOT-V3-PROBE-STATIC-ACCEPTANCE-03.json1622B / `3a434750cca5162b26c5dea62aec245352881483086117d14fad25fb26b793e2`。随后root只读renderer实际发现EP01，当时停止派发，后续前向修订及接受见下文；初审不能单独作为派发依据。原共享collector合同与原字节继续复用。

EP01：ROOT-COMMANDS/PROBE/PAIR-CHECK使用`globals().update(runpy.run_path(...))`覆盖`__name__`，实际CLI跳过main；renderer实际exit0但stdout空。root最初解析空输出失败，随后只读renderer复现已保存`R/ROOT-V3-ENTRYPOINT-EP01-FINDING.json`1473B / `2d8ae53b249595841f509adcabec635f921707a4cc177c42a70b05055ea077ac`。角色目录仍空、probe未派发、q03未耗。新target108560BD-7762-43C4-A806-A1D04BECAF86（MCP56AD84B8-413E-4143-B885-97AC946C4DD2，provider01a1dca0-89de-7581-b5e8-862d23f2b044）已真实创建但仅idle；context原证在root-v3-context-provenance-03。v1 ROOT-PROBE-RELEASE3206B / `8941acae7e68e07cc75e26e362abdc24ad3d171ea76f149f0f6b70bd86794abc`已签但未用，禁止继续派发，保留原件。FFD只修新boot-session-v2探针入口及必要pins，复用原共享source，需真实解释器CLI入口控制及89FD定向接受后root另签新release；同一未探测target保留。

并行生产映射已完成，仅供后续q03接受后实施：`R/production-delta-map-ebbc-03/PRODUCTION-DELTA-MAP-v2.json`58390B / `5e6ba77fa7388c19bd53df31c6a9ff1f89882c8726435da8253e9592f21c3456`及NEXT-ITEM.md；root核83出处join（含6个保留原argv字符串类型的payload size，不误作整型filepin）。旧生成器只生成中间版本，新包需沿final accepted字节及具名反向修订生成；I12实际根映射明确，独立foreground/formal绑定与新reserve仍未实现。无生产包生成或入口执行。
EP01前向修订已独立/root接受：新V2 `PROBE-SEAL.json`15831B / `4fb45932dc83b271ef85c3560016e8724f902402941334271f422a9b80400b32`、`DELIVERY-SEAL.json`7832B / `50014edafa3a9b80bd9204b1dac1b5a138b68775706d5a20337f7caa0fa2e5e0`；复用V1共享源原字节。独立`R/independent-v3-entrypoint-89fd-04/EP01-RECEIPT.json`13915B / `1a7d933e2a77c25fa8a2fceefda671de7143458fa188cf9b607f7e3d7bcca748`，root`ROOT-V3-ENTRYPOINT-EP01-ACCEPTANCE.json`1343B / `e1495f6c08d8e4f88a75b746ec23b435e503a85e72828fd646295c67473fc5e7`。V2新release3202B / `8c83ee4c65f9c8235dd1e3dc81799da03e24d015313e0fd32b9c0c656cae8590`，renderer真实CLI actual0/chunkbdc29e且非空合法JSON。

- [x] 新专用target与两上下文实际准入、独立/root接受。实际target probe actual0/chunk58b965，结果22215B / `17326b3e4f516b2c344a2b8ffb5a7a97ab3f9fa353a8202bb725812fb38488ae`；observer actual0/chunkc29bcf，结果22333B / `494e898506a617662697b3f1624af8418c5a1904ab5b18442a2664ecb1d140af`；PAIR-CHECK actual0/chunk5e33f6，结果2617B / `7a57e9030c5b68fa567084af1c6f7775758e427d11bf14c3357117511faedb33`。各一次，无job；89FD独立接受`R/independent-v3-live-admission-89fd-05/ADMISSION-RECEIPT.json`10467B / `9b1f271cef618840822d1233dd979dc4390505a970b1ea4607f08a020e8acf2e`，无未闭缺口。root核19直接pins及pair boundary，签`R/ROOT-V3-LIVE-ADMISSION-ACCEPTANCE-03.json`1972B / `e4375955d48bcece63f472418519894fc177baca8d1d0f6989bbd03d77c09910`。仅接受进入setup04静态准备，不授权job/资格/生产。
- [ ] setup04静态接受，q03实际接受。setup04已交付`SETUP-SEAL.json`26408B / `9fa1a520b4528be346d31ce082461f22631c8874bfd243b56a28049b56adf4eb`、`DELIVERY-SEAL.json`4295B / `4d7c6c420b959a90dcf4b84cb36fd2bc107d648b70942b37a31dfba15051c40e`；50控制、6闭包检查和14真实无副作用CLI通过，root核78/12直接pins。89FD独立接受`R/independent-setup04-static-89fd-06/SETUP04-STATIC-RECEIPT.json`20657B / `ab3f8db2a5c1b378bb97e147d74b63cbecbdff5f8ee5228822eec1707ab5a71b`；root核34直接pins并签`R/ROOT-SETUP04-STATIC-ACCEPTANCE.json`1672B / `ff4fca1dcb3ac04ed94664963210cd796ca7e43698df255140750008bc9aa352`。冻结issuer authority实际exit0/chunkc52a3d，生成`R/ROOT-REPLACEMENT-QUALIFICATION-AUTHORITY-03.json`6589B / `d6cbfce9234606643f8c4f2cc62dbe6eface739473f1360d22479e4189b77969`。另由FFD在独立目录准备实际cancel/host取证writer及合成验证，consume须待其增量接受，不能在计时窗口内现场编码。authority不消费机会；q03仍未consume、未release、未job。
q03已实际消耗并失败，不能续跑或退款。capture writer静态独立`R/independent-q03-capture-static-89fd-07/CAPTURE-STATIC-RECEIPT.json`20254B / `7a1f83909a0c10684574362ade08035036fbec78f3a61b304548e23e57e2f551`及root`ROOT-Q03-CAPTURE-STATIC-ACCEPTANCE.json`1007B / `05960a2e1bf13df5d6ef62dc4acf30fc92230fd1374e3f573e7543810a6ec79b`接受后，consume actual0/chunk38d2cb；PRE native26588最终actual0/chunk89bd8f，arm actual0/chunkc3819d；target108真实hostcancel已确认。随后CAPTURE cancel actual1/chunk9e5fb1：扫描原生历史exec时对非JSON字面JS参数strict_json触发JSONDecodeError。root未先把外部失败落入Q即调用cleanup，actual1/chunk3cdb5d拒绝并留FAILURE-cleanup；该cleanup机会不得再用。正向POST/finish/terminal/check均未执行。toy自然deadline退出（child实际97且failure-path waitpid回收；owner失败），root唯一remove-failed actual2/chunk685162完成失败移除。89FD最终失败收据已完成：23997B / `5d42c83de0c593b9001e9c9d721fe8a8286e9b19613b30728efd21adc2b59e85`；root签`R/ROOT-Q03-FAILURE-DISPOSITION.json`1397B / `20a62efcd862ff75b8ad0c804a1438204343baff11bb797d6340c09306ba0f7d`。Oracle新裁决及完整逐项对账见[后继q04计划](v25-m1-b1-q04-native-evidence-closeout-plan-2026-11-15.md)。本次失败不可当成取消隔离或资格通过。无生产启动。

- [ ] 新生产包/reserve/formal foreground绑定接受。
- [ ] 完整替代FULL1接受。
- [ ] 完整FULL2接受。
- [ ] B1 release及收尾工件。
