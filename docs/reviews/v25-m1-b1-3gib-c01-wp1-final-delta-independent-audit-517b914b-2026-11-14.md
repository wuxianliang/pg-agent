# C01 WP1 r5 具名 delta 独立审计 — 2026-11-14

**Verdict：REJECTED。** 对唯一 r5 seal 的全部本次 delta 审查已完成；唯一可行动发现为 **D01 / I12：preflight 拒绝后的条件性恢复缺陷**。本次静态检查未发现全新 lane 首次调用的即时阻断；这不构成未来生产可成功的证明。F01–F06/F08及下述依赖域未发现新问题，可供后续 I12 定向核验复用。F07维持先前源码资格范围内接受，旧 r3 保持 REJECTED。root仍拥有唯一DP2静态接受权；本报告、收据及audit actual0均不授权生产。

`N=prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r5-static-v3`。本次只审其冻结字节，未读修改中的I12 overlay。当前计划“不Git写”的范围边界并非额外新发禁Git要求；本次自身没有执行Git。未运行Oracle、业务producer/evaluator/consume、PG/provider、finite、生产或归档处置，未修改被审源码/包。独立新工件均O_EXCL、文件0600、私有目录0700。

## 唯一发现与最小修正面

**D01 / I12（条件性恢复；不是初次启动阻断）。** 三lane的 `N/lanes/<lane>/EXECUTE-ONCE.py:12` 固定 `E=BASE/'execution-01'`；`:24` 在任何PREPARE调用前执行 `assert not E.exists();E.mkdir(mode=0o700)`。`:48–51` preflight失败会留存该目录、写STOP/full_attempts=0并退出。因此，第一次在ROOT-RELEASE/生产handoff前拒绝后，下一次原授权caller会在`:24`先拒，无法到达已经支持fresh preflight-NN的 `PREPARE.py:25–32`。这是一条静态确定的失败分支，不需要启动生产复现。当前三lane execution-01/run-01/root释放槽均未物化，首次进入不触发这项已存在目录的拒绝。

原要求准确来源：计划 `docs/plans/v25-m1-b1-3gib-closeout-execution-plan-2026-11-14.md:15`：“**静态/targeted controls/preflight拒绝不消耗机会，保留每次attempt。**” 已接受对账 `docs/reviews/v25-m1-b1-3gib-c01-implementation-oracle-reconciliation-2026-11-14.md:24` I12：“按原不消耗机会政策支持独占新preflight-NN，保留失败attempt”，且须核“JSON/下游fresh_freeze反向绑定，不得覆盖旧输出”。当前只修PREPARE allocator，未修它的实际caller边界，故I12未闭合。

最小修正：caller采用独占fresh attempt目录及其具体输出引用；同时保留lane级独占生产intent/handoff约束，**任何交给原生产owner或是否交付UNKNOWN后仍禁止重试**。只补拒绝→fresh caller/preflight的定向seam及受影响命令、包、图、输出形状/reserve反向pins。无需新业务门、泛化资格或F07重跑。最终仅核交接的不可变I12 delta；不读取修订中版本授接受。

## 已核 delta 与控制证据

| 域 | 实际核验依据（N内路径） |
|---|---|
| F01 | PREPARE:52–58先精确核history explanatory_only/receipt=false/changes_PG_owner_state=false及历史pins，只排除original_campaign_history；active spec/upstream仍拒PENDING。旧PG责任不被清偿。 |
| F02/F03 | full reader:743–772；独立从原matrix assertion_registry重建6679 IDs，从实际resolutions AST重建13个disjoint PROOF_IDS，物理exact union=6692。每extra proof executor必须等于其key。六resolution的id/proof_ids/A4 release SHA按原overlay精确比；RESOURCE004诊断字段及RESOURCE009 NOT_GRANTED保持。binder:99明确assertions=6679/assertion_receipts=6692，其他fixed counts未发现混域。 |
| F04 | full reader:837–928；运行侧固定/tmp.resolve，与原TMPDIR=/tmp、ownership/admission/outer/token request/ACK联结；正常终态要求真实路径缺席，不复活已删runtime。cleanup失败、exists/retained/ownership终态冲突继续拒绝。原request/ACK SHA按canonical无LF核。 |
| F05 | prefix reader:323–357；诊断分支以before/AFTER/receipt/contract source关联，未强制原producer未写的worker.source_aggregate；若出现冲突仍拒。FULL正常worker source要求保留。 |
| F06 | 两reader _check_outer：type(samples) is int且>0，bool/list/0/负值拒；用admission_source_*实际键。outer/admit分别读取其实际文件SHA，前后相等；不拿750 aggregate作文件SHA。 |
| F08 | 两reader _check_source_external；external.external_binding逐项path/size/SHA/mode；Python精确provenance/runtime_verified/full_entry，closure_input绑定spec.python_closure并重读closure文件，files精确比；整Python身份对qualified capture，不用解释器SHA替closure。保留before==after。 |
| I13/I14 | binder:103先O_EXCL写SCHEMA-AUDIT再require无failures；拒绝不丢明细。最终reader全部函数AST与F07-bound被测版本相等；相对r3只有具名修正函数变化，原FULL consume/proof函数未变。 |

已直接读控制driver、变异目标及实际结果，而非用PASS字符串代替依据。63个早期seam进程7×exit3/56×exit2，driver后续actual1（权限fixture错误）；F06/F08 96进程8正控exit3、87预期负控exit2、另1个正控在F07切换时actual2，driver1，均保留。F07-bound定向10项/7进程5×exit3、2×exit2、driver0补该source绑定。最终verification-01 driver0，三个fresh reader bundle各exit3/failures=[]/acceptance=false/runtime_pass=false；另有非synthetic PG删除终态、真实nested输入形状、outer错误类型/键/SHA、proof executor错/缺、source错配及binder失败落盘seams。没有重放这些控制或生产；final verifier只测PREPARE allocator、未测caller拒绝后再进入，正是D01遗漏处。控制数量不是新增门。

## 原义务保留、执行接口与权限

原FULL `_check_full_consume:806–833` AST未变：61 observations的实际文件名为`0000.json`至`0060.json`（str(i).zfill(4)，文档00024/00060只是标号，无命名冲突）；boundary逐项、monotonic严格递增，a4-after 278、tail284；每条调用check_association，并在25..60每对consume重复核seals及facts/readset captured path/SHA，不按6keys去重。18consume/36tail/6keys×6rounds及原assess_complete/require_full_obligations仍强制；这里不运行producer或proof validator。原recipe checks/common/required_counts/on_failure与r3逐字段相同；C01只前向supersede owned/inner RSS为3221225472B，旧2GiB recipe仍历史，其他业务/资源义务不豁免。

四层继续绑定同3GiB：实际源码B1_SAMPLED_RSS_LIMIT_BYTES=3*GIB、inner RSS `>`拒及owned `<=`接受；qualification的未变RSS域复用；reader/profile真实sample检查；三lane spec/owner budget。F07已接受收据SHA `8257d31ff7f4d3580eda90118699bfeb0233e8a15e1f95a7492f62ffe6c3d0f1`（39846B），本次重核750文件及closure46、v3 handoff/rebind/R4反向pins，无需泛化重开七域。

实际拓扑：root填750行candidate/v3 controls/R4、逐lane release/reserve/upstream及coordination → caller `--root-upstream-sha256` → 监控prepare `--root-inputs-sha256` → ROOT-RELEASE/fresh_freeze → 同PID exec原foreground owner `--root-release-sha256 <sha> <LANE>_ONLY` → Guardian两阶段同PID → admitted worker两阶段同PID → registered groups/fixture → 原terminal → root实际AUDIT-DISPATCH → POSTRUN-AUDIT-ENTRY → binder/schema/supplemental → **另行原完整recipe独立审计与root接受**。完整argv在AUDIT-COMMANDS，末尾槽与实际parser逐lane核对；没有用省略向量执行。binder显式overall_lane_accepted=false/production_acceptance=false，不自授下一lane。prefix→FULL1→FULL2的前驱接受及原机会消耗/UNKNOWN规则保留。

权限独立stat核：五祖先dev/inode/uid/gid/mode等于旧capture；ctime确实改变，不声称恢复。1457 external own metadata（含ctime）无差异且不含该五祖先。8个错误0700期间的新历史bundle原样留存；最终fresh captures3825只读完整性入口实核。N文件0600/目录0700；27个历史optional-mode记录只核声明的path/size/SHA，不推断mode。此恢复不构成生产或静态接受。

## Reserve与pins

19项=原12个cap对象+7个新增postrun输出；FULL schema captures由404增至407，prefix337。按实际canonical ensure_ascii=False+LF与symbolic数字原平台宽度独立重算七输出，核逐项B、每阶段A与D、unique-inode生命周期。payload224813/logical158695957/SHA c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849、writer bytes/device16777230适用域未变；partial→hardlink→unlink/final同inode只计一次。

| lane | B_accounting | A | D | C=max(B,A,D) | R=168787968+C |
|---|---:|---:|---:|---:|---:|
| prefix | 14471416 | 14487552 | 14499840 | 14499840 | 183287808 |
| full1 | 14800393 | 14815232 | 14819328 | 14819328 | 183607296 |
| full2 | 14800393 | 14815232 | 14823424 | 14823424 | 183611392 |

物化去重按集合：`R=charge(未来新增对象集合−已物化inputs集合−baseline集合)`，不是从free再次扣static/测量模板；它们已体现在实际F。未来payload和19输出仍未存在，postrun不豁免；B/A/D取max不相加、旧R不作floor、不加whole-run。当前R是接受方法的经验charge，非未来充分界。实际依赖边界仍需`F−R>=13958643712`，新增authority/dispatch先物化再测free；更高适用allocation按原component-max前向计入。未用历史free替实际准入。

独立从85份实际JSON重建355 pin occurrences/347 unique edges/114 nodes，拓扑序无环。OUTPUT-SHAPES正文为capacity-only/never-reader-positive的未来placeholder，不作实际pin依赖；模型文件自身、maps与inventory仍为真实被pin节点，无漏反向闭环。

| 关键输入 | Bytes | SHA256 |
|---|---:|---|
| N/FINAL-STATIC-DELIVERY-v7.json | 250591 | a5fcc27a6f0a71d0a27989d8c2815ed022a7d35c209b0916f40f2514d28c6989 |
| N/REVIEW-STATIC-v8.py | 6056 | 53b65c29f4ca8124df52f07248466e003cf2adf4373084147410af93788c8939 |
| N/full/full-reader-v8-3gib-c07.py | 78447 | fff402ae90908743b67d4d2714fb6f1afa085918bf11c0eaef52fa6b9db903e5 |
| N/prefix/prefix-reader-v8-3gib.py | 72325 | 2d67219215b807ef13fb93d406ef8d6629fa00f15e83f2d2a159043d7e2a857e |
| N/HASH-CLOSURE-v3.json | 49413 | 8a85f5e3b195c3cf393fd5f419e6ade88a2042dc28010dba316f83c74c6968fb |
| N/RESERVE-INVENTORY-v7.json | 53094 | 4561a490f702bc8e6bd2e36aebe4b9cd3bb1ef0ec339909735e0cb0beeeed3e4 |
| N/AUDIT-COMMANDS-v3.json | 112093 | 9f207bf84a5e11b4dadc5d239e6bbeaffb51094ca2fa26395c0a8964a57854f2 |
| v3 source750（文件SHA） | 121408 | e5aa302db16b196d395dc8938aa4ec886df975f3e2a9eb7f74c1e778bcaefcb7 |
| v3 closure46 | 1812 | db2b482e21101963be811edd856e5801f387f8bae28875ec22239d9641ab628c |
| v3 qualification handoff | 4191 | 9e97aae1c31b71511bf26cf4080f76df2bf7e252076174c076cca4afff5e98aa |
| v3 qualification rebind | 44091 | 2bc17de3a616771849bcd7f43611510edbad5f49d9dc8d1a40d113bdd14b11cb |

source aggregate为`755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`，不是source manifest文件SHA。三lane package SHA依次为prefix `97981dc183b78e48de9383db1d0770e893e58c3b3c60ede3940d415894ca615b`、full1 `1cfb43f32ba75f459e5aa544af1bdb82fa7a460ae7f355e1a4a41643b29618e6`、full2 `1458d14de7ff3690967c23feb201dfbb49b4aace95f989b23c6fbeaf5be17966`。

本次完整性入口使用绝对--seal只读运行actual0（644工件/750source/3825captures），与语义审计分开。独立stdlib审计50项核验完成，最终actual0只表示核验程序完成，**verdict仍REJECTED**。审计者自身两次harness错误已留存并仅以新版本纠正，不是包缺陷；未覆盖旧工件。

唯一最终简明收据：`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/independent-audit-517b914b-wp1-final-delta-04/WP1-R5-FINAL-DELTA-RECEIPT.json`，**24659B / 8de379fe12d24df85b9f7eff0017b5a0c3ef844635b042c028b57422b42cefb5**。内含唯一D01、精确caller/prepare/package与关键输入pins、控制失败分类、可复用域、50项核验及详细机械结果引用。已审/未审边界如上；不声明原生产或完整项目证明，不重复泛化原已证域。下一步仅root交付不可变I12修正后作变化范围核验。
