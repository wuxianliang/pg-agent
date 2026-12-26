# B1 WI3：生产取证、容量域与 fresh carrier 收尾

**Oracle reconciliation**：group CABF1416-CAB5-4F59-BAF8-D6F577D8522D，本次1/2完成；Astra `new-chat-oracle-2-FA742A`完成，Opus `new-chat-64538B` provider未返回有效答复（Context Builder query completed without a response），无技术主张。全文已读至End-of-group。导出`prompt-exports/oracle-review-2026-11-15-161548-new-chat-64538b-ffe2.md`23402B / SHA256 `32c83fb3295d921d5caf9ea9f447a330ecf168f09c124adb5b338257022174c5`。Astra开头重复/截断的W01草稿与后文完整W01合读；重复主张合并，草稿给出的具名容量域`WI3-NEW-EVIDENCE-CAPACITY-01`保留。Verdict=Request changes；当前不能launch。

用户持续授权按Oracle推进直到B1通过。本计划只前向闭合WI3，不重开已接受资格，不增加生产机会。R=`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/`；C=`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/`。同worktree/branch v25/m0-baseline/HEAD324ca7396b7f72ce5de8555766162bed618a630f。

## 当前证据

E1：q05独立实际接受18732B / `0d3a52e24829838be85cb55b8220921e6ab12dd13a85b6d178bbb81a54ac386b`，root核38refs含2prefix并签`R/ROOT-Q05-QUALIFICATION-ACCEPTANCE.json`4776B / `732a3e8500773cd057446853bcf7e5a2783e08a9e064f2c8d6609a0f6640e1b4`。READY24.647s/上界24.823s，全部原期限、hostcancel、childwait7、同owner launchd17、GONE/空组/移除149.923s闭合。仅process-only；target waiter无原生OS终态/CommandExecution−1不作为生产foreground0。

E2：`C/dp2-v6/revisions/r10-q05-production-01/`可审核静态阶段，非最终包。STAGE-SEAL2067B / `4fb4869b025cdc71fc1a9e67f5be9fbf59e6b619e6724392ed9e8ddd2d4e8e08`；INDEX24203B / `608a22f505bb6407aa61e6c610ab8a2452d3c49113d3bbe969c9864c571d1823`；root核79pin引用。控制32/20/48/5各自actual0，非独立case总数；最后capture forwarding仅syntax/integrity。早期解释器/导入错误及fixtures原样保留。

E3：root供Oracle完整20源/模板bundle157753B / `adf4f71c9d9c45527350042a10367ae1898c983ce7067fec91ff2b17c4293fd4`；源为E2以及原r9 FULL-I12-ATTEMPTS-v2。root另spot-check STATIC-IO:26–27缺字段pin可过、FOREGROUND-READER:45–55普通identity比较/未固定子路径、NORMAL-DELIVERY:26无os.walk onerror及:34宽松completion相等、adapter:19固定carrier command release、generator:137/162固定carrier01。

E4：原3GiB/Q05/WI3合同、已接受r9-final业务域/source750/closure46 aggregate755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd；fresh278原双接受。原FULL1失败保留，仅C01-FULL1-REPLACEMENT-01和原未用FULL2；两者尚未launch。

E5：FFD `R/b1-release-contract-ffd-01/CONTRACT.md`和RECEIPT-TEMPLATE.json，尚未发行；原3GiB计划§4确实只固定最终文件名和内容合同，未固定私有父目录/schema。

## 全部实质主张对账

accepted代表采用修订/复用边界，不代表待做实现、计量或生产已通过。

|ID/来源|核证依据与采用范围|disposition|
|---|---|---|
|W01/Astra首段及完整§P1|E2 RESERVE-UNRESOLVED实际writer/caps/原B/A/D及E4容量方法；新增具名WI3-NEW-EVIDENCE-CAPACITY-01，以完整writer grammar、已物化历史和具名经验拓扑/真实serializer投影新成员数/raw/stream/metadata上限，允许来源明确的二次幂向上工程余量。不是数学保证，不默填零/旧R；实际消费者增量检查，query仍4s有界读取且截断失败，stream接受检查且不向caller继承RLIMIT_FSIZE。|accepted|
|W01计量/失败/适用性子主张|E4原生命周期定义；一次具名metadata-only accounting-layout活动含FULL1/FULL2两场景，真实非sparse分配、共存/复制/发布/目录/xattr，B/A各总量峰、A按unique dev/inode含目录、D实际非负free下降、C=max(B,A,D)。已物化不重收、未来序列化/副本仍收、I12一次、8MiB行限制不额外收费；不跑业务/preflight/native/PG/资格，不将容量镜像送成功reader；失败UNKNOWN停不自动重测。合法拒绝增加历史后重核容量适用，超域仅交棒前前向修订。|accepted|
|W02/Astra§P1|E3固定目录/command/release冲突及原I12helper allocate/rejection/history。lane release绑定静态模板/具名实例化规则/原opportunity；串行锁内原positive no-handoff拒绝历史派生execution序号，O_EXCL独立carrier槽，不预建execution替代caller allocate；PENDING/UNKNOWN/并发拒绝。所有adapter/observer/capture/reader/delivery绑定实际command，收齐历史；新增早期preflight refusal分支，不要求不存在的正常owner running snapshot，不生成成功delivery。旧carrier明确终态/按身份清理且无交棒后才下一attempt，不增加生产机会。|accepted|
|W03/Astra§P1|E3 reader只pin自选子路径、bridge仅证明命令exit；按W02实际command/runtime固定dispatch/adapter/query/stdout/stderr/snapshot/terminal/native binding/sourcecopy全部路径，继续O_EXCL/source认证。running观察须在command-spawn及I12 HANDOFF后、真正owner live时进行；异路径同形重新pin负控拒绝，不事后合成。|accepted|
|W04/Astra§P1|E3 STATIC-IO输入子集比较和宽松对象==；严格必需path/size/SHA、合法optional mode、完整identity/group数值，completion/worker/outer复用typed comparison；缺SHA/size、boolsize、floatidentity/groupbool0、嵌套类型漂移拒绝，有无mode合法形状保留。|accepted|
|W05/Astra§P1|E3 os.walk无onerror；真实枚举错误传播拒绝、不跟随symlink、canonical carrier历史名称，真目录枚举失败负控与原file/dir/symlink/hardlink正例。|accepted|
|W06/Astra§P2|E2明确覆盖缺口；最终capture writer→binding→bridge/reader完整隔离控制（source/prefix/call/continuation/caps/O_EXCL），最终generator新render覆盖latecommands/attemptpaths/pins及每项argv[5]全文；确认实际postrun wrapper调用normaldelivery且失败传播；负控须命中目标拒绝原因，不用无关KeyError冒通过，旧控制范围如实保留。|accepted|
|W07/Astra复用|E1/E4已接受域；q05不重跑，source/原业务/资源期限不重开；保留launchdforeground与observerexit分工、同PID关联/独立live观察、typed三退出、completion9键/Guardian及worker真实wait、r9与73独审职责。新静态仅差异/反向依赖；原生产本来要求的前后核验仍执行。|accepted|
|W08/Astra收据|E5/原§4；采用唯一R/b1-release-final-01/B1-RELEASE-RECEIPT.json、format c01.b1.technical-release.v1及未发行合同；prefix2/FULL0/q05carrier区分、null不默认成功/audit0不等ACCEPTED、公共文档路径不反pin避免环。成功reason原null或缺失须引用原语义，不发明文本；W01修约和最终静态接受进入authorities/production_static。仅全合取后发行，M1/product/business/Git/生产重试/B2执行仍false。|accepted|
|W09/Astra执行顺序|E4原机会和门；新同级revision修W02–05→冻结W01容量/边界控制/一次计量得真实R→W06/final字节封存/独立root静态接受→唯一FULL1 replacement→完整接受才FULL2 prepare/launch→双FULL接受后B1receipt/公共收尾。生产交棒后失败UNKNOWN不退款；FULL1展开保持到FULL2独立审计后。当前可实施/离线/具名计量，不能bootstrap生产/consume/发行B1。|accepted|

## 三项推进工作

1. **生产证据和attempt修正（大）**：EBBC在r10同级新revision实现W02–W05，保留r10原件；定值W01具名容量清单、来源/投影和一项计量执行包，完成容量边界及W06受影响离线控制。完成标准：每项源码/控制/反向pin可审核，适用域清楚、无循环/未来值、生产未执行。
2. **计量与最终静态接受（中，依赖1）**：按W01一次具名活动实测两布局，保留逐阶段B/A/free/D/错误和真实新R；计量输入不能作为生产证据。计量失败/UNKNOWN停，不自动再发。对最终generator/全部latecommands/argvbody/authority映射及数值做独立/root静态接受。容量值与实际消费者须同版本，不能用旧R或fixture值填生产R。root逐门推进无需再向用户询权。
3. **两批与release（大，依赖2）**：原fresh F−R门下FULL1 replacement唯一运行并完整原73独审/root接受，再FULL2 fresh prepare/launch/完整接受及跨批身份。按W08唯一收据和原全部合取发行B1并完成公共Result/reconciliation、README、coverage/deviation/progress；B2不执行、M1仍INCOMPLETE。

## 不变量

3GiB=3221225472，F_launch−R_unmaterialized≥13958643712，run free8GiB/scratch6GiB abort5.5GiB、command240s/Guardian14400s/owner14430s保持。原284commands/6634requests/607obligations/6679assertions/6692物理receipts/30golden3mutants6overlays、A2 224813/A3 762及3locks、278seals/18consumes61observations/H42/PGNUM/原PG及三gap/所有AFTER不削减。生产不pack/restore；不改变候选/Guardian/PG，无新资格机会/生产重试权，不Git/main/B2。所有失败原件/冻结包保持0700/0600、O_EXCL/no-follow/fsync。

本计划被pin后保持字节；动态进度写`docs/reviews/v25-m1-b1-q04-execution-progress-2026-11-15.md`。当前B1未release。
