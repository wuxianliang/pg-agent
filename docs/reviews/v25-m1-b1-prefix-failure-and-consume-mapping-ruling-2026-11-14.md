**Oracle reconciliation**：R02 双路 2/2 completed，无缺失 lane；完整 export 已读至 `End of Oracle group: 2 lanes above.`。本文件记录失败事实及静态映射裁决，不接受生产，不恢复生产机会。

# B1 P prefix 失败与 FULL consume 映射最终裁决 — 2026-11-14

原 prefix 为 **REJECTED_INCOMPLETE_ORIGINAL_PREFIX**；**P 链 STOP，Q NOT_TRIGGERED**。FULL1/FULL2 原 lane 仍 LOCKED、未启动，在原合同下不可达。FULL 映射静态语义已确定，实现、controls、费用和包全部 DEFERRED。**B1 UNVERIFIED / 未 release / M1 INCOMPLETE**。

## 1. 身份、权威与核验范围

- worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；branch `v25/m0-baseline`；HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。
- source750 / closure46 aggregate `9691f40530a9241365e44e8b86c3f880577271adb9a4b30cf7b3cdc8ac167615`。冻结689、insert-only、三函数字节、原预算/guard/Q条件不变。
- 原 closeout 计划 §4.4、§7、§8、§9 保持权威；DP2 历史接受见 `v25-m1-b1-dp2-acceptance-2026-11-14.md`，不追溯改写。FULL 私有映射的错误由本 R02 前向说明，不能继续将旧包当作 FULL 可执行接受。
- 失败事实见 `v25-m1-b1-prefix-resource-failure-oracle-case-2026-11-14.md`；静态展开见 `v25-m1-b1-repeated-consume-static-evidence-2026-11-14.md`。前轮 `v25-m1-b1-full-reader-mapping-reconciliation-2026-11-14.md` 的六 tail/各一次前提被本裁决替代，旧文档原字节保留。
- 独立审计核全部29684原成员的 bytes/SHA、已捕获 stat/xattr、ancestor 和 exact sets。root 核最终审计收据的10项直接 pins及关键原结果字段；root 未重做29684成员审计。本轮复核 root 收据、输入核验收据、Oracle export、三项静态交付和冻结文档的 size/SHA/mode。

Oracle 身份：group `EC8EBE7E-BD29-44CC-A70D-190F4EF62275`，裁决 `ORACLE-B1-FULL-MAPPING-20261114-C01-C02 / R02`。

| lane | chat | model | 结果 |
|---|---|---|---|
| L1 | `new-chat-FF6E02` | `claude-opus-5-5` | completed |
| L2 | `new-chat-oracle-2-79698C` | `gpt-6.1-sol-xhigh` | completed |

工具返回的完整 export 路径：`/Users/wxl/Projects/pg-agent/prompt-exports/oracle-plan-2026-11-14-135037-new-chat-ff6e02-eed3.md`；RepoPrompt 实际读取 bound worktree 对应文件。32161 B / SHA256 `009e404852c6af150609a758e3759a55323bc418c2f22eed5b3a21ad65a233d5`，mode0644。下表按主张来源逐项处置；合并项仅合并同义主张。

## 2. 双路实质主张库存与处置

证据缩写：E1=原计划§4.4/§7/§8/§9；E2=失败 case、原独立72项 verdict及已核原结果；E3=静态 REPORT/SCHEDULE/C01-CALLEE-EFFECTS 与 pinned registry/matrix；E4=本轮 root 两收据；E5=R02完整 export。每行 disposition 只有一个值。接受“UNKNOWN 应保留”不等于接受该命题为真。

| ID | 来源 | 主张、核对证据与处置理由 | disposition |
|---|---|---|---|
| R01 | L1 §3.1；L2 current-state | caller actual1、outer process actual2、worker actual-15；classified2单列，outer-result.exit属于worker。E2/E4一致 | accepted |
| R02 | L1 §3.1/3.2；L2 current-state | owned2407383040 B超过2147483648 B；worker2366685184 B本身亦超限。资源终止已证，不能仅归因parent，也不能推定某个对象/allocator为原因。E2 | accepted |
| R03 | L1 §3.2；L2 current-state | 266/278命令、前266全部原joins及compile域通过；后12未尝试，observations仅2/17；缺seals、AFTER、supplemental，不是成功诊断prefix。E1/E2 | accepted |
| R04 | L1 §3.1；L2 current-state | 保留source/Python/external/module before-after匹配及4847样本原监控域无loss；未捕获终态三AFTER不能由此补齐。E2 | accepted |
| R05 | L1 §3.3；L2 current-state | 原72义务保持32 PROVED /14 FAIL /26 UNKNOWN；封存一致性是捕获域一致，不是writer/evidence干净或生产接受。E2/E4 | accepted |
| R06 | L1 §2.1/3.3；L2 current-state | binding及spill的poison/type/count/exact-type/scan检查在mkdir之前；无heap/stack/exception/poison持久化状态，writer中断一致性及resource-only仍UNKNOWN。E2及原源码边界 | accepted |
| R07 | L1 §2.1 | 将私有目录不存在表述为已证明“执行没有走到mkdir”过强；它只约束保留的持久化结果，不能排除mkdir前校验/扫描/异常处理被中断。采用L2及E2的有限结论 | rejected |
| R08 | L1 §3.1/3.3；L2 R02-Q/EVIDENCE | 原§8的writer/evidence-clean、resource-only UNKNOWN已足以阻断Q；P唯一机会已耗，原P链STOP。E1/E2，无需另加门槛 | accepted |
| R09 | L1 §2.2/3.1/3.4 | 将§7.1成功prefix的RETURNED_UNUSED及owner completion另立为§8额外Q禁令，未获原§8支持；PG及owner状态单列保留，停止依据已由R08充分成立。E1/L2 R02-Q | rejected |
| R10 | L1 §3.1/3.4 | 将owner postflight失败等同于已证原native identity清理域失败，会混淆责任域。268 identities exact、allgone/reaped及266nested terminals保留；owner AssertionError/无completion亦保留。E2/L2 R02-PG | rejected |
| R11 | L2 R02-Q | 缺成功seals/AFTER/supplemental可拒绝prefix，但不能仅以这些成功工件缺失另造Q禁令；Q按原中断一致性条款判断。E1 | accepted |
| R12 | L1 §3.3；L2 R02-EVIDENCE | 无已指明、可只读取得且足以闭合关键中断状态的现存载体；first prepare、input落盘、mtime、样本序列不能排除校验失败。停止泛化寻证，不声称证明一切未来证据绝不可能存在。E2 | accepted |
| R13 | L1 §3.3；L2 R02-EVIDENCE | 不重做29684核验，不重建expected/evaluator/scan/seal/consume来冒充历史事实；不靠后来GONE、probe或补completion修旧记录。E1/E2 | accepted |
| R14 | L1 §3.2；L2 R02-Q | 四份operator stdout/stderr0644及postterminal index actual1/b1_phase_private_mode单列包装政策FAIL；父0700、stderr空或未发现披露不豁免0600，不作为RSS原因或篡改证据。E2 | accepted |
| R15 | L1 §3.2；L2 R02-Q | 审计零symlink计数、Darwin listxattr、字段绑定、构造语法及四工具0644偏差保留；新final-01正确发布只完成失败审计，不修生产/原metadata。E2 | accepted |
| R16 | L1 §3.4；L2 R02-PG | PG可给有限说明：0fixture request、outer.fixture_runtime=null及原时序支持未到A4/PG；缺worker字段继续UNKNOWN，原PG值及owner AssertionError不变。E2 | accepted |
| R17 | L1 §3.4；L2 R02-PG | 说明必须explanatory_only=true、receipt=false、changes_PG_owner_state=false；不生成RETURNED_UNUSED/completion，不产生prefix/Q资格。精确字段只引用确有原pin，不把结果文件当交还receipt。E2/E4 | accepted |
| R18 | L1 summary/§6 | 将FULL原lane文件由LOCKED改为STOPPED没有必要；采用L2：链STOP、原lane仍LOCKED未启动且在原合同下不可达。E1/E4，旧lane不改 | rejected |
| R19 | L1 §3.3/§4/§6 | root接受失败事实审计可以有窄协调收据，但它不构成新的业务验收或PG交还门。E4已发布且production_accepted=false | accepted |
| R20 | L2 §6 | 无需再制造一个业务接受门或重复证明STOP；E4仅为协调性失败事实接受，与此原则一致，不另发重复收据。E1/E4 | accepted |
| R21 | L1 §2.3/3.5；L2 R02-C01 | A4真实candidate.commands零追加，integer4/H42两条；A4 seal278、最终late284，各consume核原278前缀。零追加不等于A4无IO/子进程。E3完整callee域 | accepted |
| R22 | L1 §2.3/3.5；L2 R02-C02 | 原正常路径6轮A2→A3→A4＝18consume/36尾观察，构造1轮、registry零基6528一轮、overlay603–606四轮；没有其他consume。E3 | accepted |
| R23 | L1 §3.5；L2 R02-C02 | 撤回六tail、各一次、U-S4恰好3×及“第二次同名boundary即非法”的N8前提；原recipe无once限制。超出准确schedule的额外/错位重复仍应拒绝。E1/E3 | accepted |
| R24 | L1 §3.5；L2 R02-C02 | 全局61条、a4-after=00024、后36条full-key相邻before/after、commands284，最后00060为第18次A4 consume-after；不能按boundary去重或只核末轮。E3 | accepted |
| R25 | L1 §3.5；L2 R02-C02 | 原身份、seal前缀、readset/facts、时序/资源样本及每次consume/proof_validator全保留；轮次/调用来源仅静态注解，不新增生产round/stack字段。E3 | accepted |
| R26 | L1 §3.5定性 | “新映射整体比旧更严格”不成立：新旧接受集合改变，旧reader会拒绝合法重复路径；应记源忠实纠错及行为差异，不能称行为未变。E3/L2 R02-C02 | rejected |
| R27 | L1 §3.5；L2 R02-C02 | 私有映射可纠正，不改原recipe/consume/生产源码，不减proof_validator，不按未来actual择次数；作者§6.3发现冲突即STOP正确。E1/E3 | accepted |
| R28 | L1 §3.5 controls；L2 controls | 如未来恢复实现，定向覆盖61条positive、旧6tail/缺增轮/配对/顺序/短key/中间关联/末端/seal及digest错；维护外层pins令负控命中目标；schema positive3、negative2、driver0仅控制完成。当前均未执行。E3/E5 | accepted |
| R29 | L1 §3.5 controls；L2 controls | 不无条件重跑原25项，仅变化/受影响逻辑及必要关联控制；其他域凭适用的逐hunk等价证据复用，不自动迁移qualification。E5 | accepted |
| R30 | L1 §3.6；L2 controls/§4 | 因无可达生产消费者，新reader/schema、controls、FULL-only closure、reserve费用、lane包及独立实现接受全部DEFERRED，不因静态结论自动完成。E1/E3/E4 | accepted |
| R31 | L1 §3.5撤回A/B | 当前A/B包路线不实施，记DEFERRED；这不否定未来另立任务使用FULL-only反向依赖隔离和无环前向pins的方法。E5/L2 §4 | accepted |
| R32 | L1 §3.6；L2 R02-C02/§4 | 静态结论仅绑定source9691及准确matrix/registry/overlay；未来候选须重核自己的输入，不能继承资格；静态source refs xattr NOT_CAPTURED保留，不免runtime metadata/十二cap。E3 | accepted |
| R33 | L2 §4 | 若未来具名恢复，独立FULL-only新版本、复制受影响反向依赖、前向新pins/无环包；不得回写prefix共用文件；费用按原接受方法逐项对账，不能直接沿旧总R或立总R下限。当前不执行。E1/E5 | accepted |
| R34 | L1 §4/§6；L2 §4/§6 | 最短本轮收尾为前向裁决说明及窄收据，更新可变进度；保留两case、DP2、原计划、旧包/运行原证/原4tracked修改，无Git或生产动作。E4及本文件 | accepted |
| R35 | L1 §5；L2 §5 | 放宽Q的writer/evidence/resource-only条件须具名修约，并记录未排除风险；原P仍失败、UNKNOWN不改clean，不能再称满足原Q门。E1 | accepted |
| R36 | L1 §5；L2 §5 | 新P机会、新候选/重试/finite或提高RSS等预算分别属原范围外；改一项不改其他项、不产生FULL/release资格。原§8禁止第三候选/加预算退路。E1 | accepted |
| R37 | L1 §5 | “新P机会必然使全部原资格作废重来、新PG owner/全部reserve必重建”过度泛化；具体新身份及变化输入须由具名修约界定，不先判全部资格失效，也不据此允许复用。E1/L2 §5 | rejected |
| R38 | L1 §5；L2 §5/§6 | 用户既有按Oracle修订授权不自行删除唯一机会、Q正面证据、有限预算等硬门；本轮不实施范围外路线，停止自动派发。E1/E4/E5 | accepted |

本表没有待恢复生产才能裁决的开放项。原26个UNKNOWN完整保留于审计；“没有新的决策待裁决”不表示这些事实已获证明。

## 3. 原失败分域及 Q 终局

| 域 | 已证事实与边界 |
|---|---|
| actual/classified | caller1 / outer process2 / worker-15；classified2仅分类；outer.error为resource / Unverified / guardian.tick / b1_guardian_rss_resource，非null |
| resource | 最后owned2407383040 B >2147483648 B；worker2366685184 B。4847样本，仅末样本越限，原监控记录域无loss；不推定对象级根因 |
| 已执行部分 | 266条intent/final/raw/admission/ACK/nested/dependency joins及compile域通过；剩12条未尝试；原17 observations仅2，最后catalog-released-prior-before，随后prior-begin |
| 接受缺口 | 缺两seal、三AFTER、supplemental等55捕获；无worker业务result及专用reason；原72项为32/14/26，prefix不接受 |
| writer关键UNKNOWN | input落盘、prepare/verify成功不证明后续binding/spill校验或扫描成功；SIGTERM可能打断校验或异常处理，原状态无持久化载体 |
| native清理 | 原268 identities exact、allgone/reaped/errors[]及266 nested terminal已证域保留；未捕获syscall历史不补造；owner postflight AssertionError、无completion单列 |
| 包装/审计偏差 | 原operator四日志0644及index actual1、独立审计工具适配/构造/权限偏差原样保留；不chmod封存原件，不混为RSS原因，也不推断业务篡改 |

原§8要求“仅资源失败”及evidence等域正面成立；其中writer/evidence-clean及resource-only **UNKNOWN单独已阻断Q**。失败后封存一致不能补出历史poison或exception。缺成功prefix工件不另立Q禁令；PG/owner状态也不另造§8硬门。没有已知可恢复且能排除关键验证/身份失败的现存证据，停止继续泛化取证。P唯一prefix机会消耗，完整finite remaining0；不Q、不重跑P/finite、不启动FULL、不release。

### 有限 PG 责任说明

`explanatory_only=true, receipt=false, changes_PG_owner_state=false`。

原fixture-runtime request为0，outer.fixture_runtime显式null、原命令及阶段顺序支持未到A4/PG/formal。worker的fixture_launch_attempted和pg_completed缺失继续UNKNOWN。原native清理已证域保持；原PG_owner逐字为 `NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`，owner postflight `ROOT-OWNED-VALIDATION.py:158` AssertionError，无completion。本段只引用失败case已列原记录与pins，不新增逐字段ledger交还声明。

本段不能证明RETURNED_UNUSED、原owner交还、缺失worker字段为false、prefix接受或Q资格；不写原ledger、不补completion、不运行新probe/GONE/signal。

## 4. C01/C02 静态替代映射及 DEFERRED 边界

绑定当前source750/current9691；matrix9637871 B / SHA256 `12d1d628b59e24a71b2a704dffacec1b6ae738e7ac6b72affb3d3fdbe63bdac5`，其他准确输入路径/pins沿静态SCHEDULE。A4对真实candidate命令表零追加；integer四环境各一条、H42两条，故A4 seal278、最终284。所有consume用原278 digest前缀，最终284完整join仍须履行。

| 轮次 | 源调用 | consume序号（1基） | 全局observation（零基） |
|---|---|---|---|
| 1 | build_resolutions构造 | 1–3 | 00025–00030 |
| 2 | registry[6528] B1.ASSERT.NATIVE.ORDER_INVARIANCE，kind RUST_NATIVE_AND_FULL_REGRESSIONS | 4–6 | 00031–00036 |
| 3 | obligation603 B1.ORDER.DUPLICATE_FIRST_POSITION_LAST_VALUE | 7–9 | 00037–00042 |
| 4 | obligation604 B1.ORDER.DUPLICATE_VALID_OVERWRITES_INVALID | 10–12 | 00043–00048 |
| 5 | obligation605 B1.ORDER.NO_DUPLICATE_REVERSED | 13–15 | 00049–00054 |
| 6 | obligation606 B1.ORDER.CODEC_INVARIANCE | 16–18 | 00055–00060 |

每轮按完整key `B1.REGRESSION.A2 → B1.REGRESSION.A3 → B1.REGRESSION.A4`，每次before/after严格相邻。全局61条，前25条不变，a4-after位于00024；后36端点commands均284，最后00060为 `B1.REGRESSION.A4:consume-after`，其后无观察。a4-after在integer/H42之前，不把其commands改为284。包括a4-after的尾段共37条。

旧六tail/各一次及按同名marker唯一化的要求撤回；不能去重、过滤或减少proof_validator。未来controls须涵盖完整positive及截短/多轮/错位/短key/中间关联/seal前缀等负控，沿synthetic3/negative2/driver0原义；目前一项也未运行。

**STATIC-RULING-RECORDED / IMPLEMENTATION-DEFERRED-NO-CONSUMER**：不生成新reader/schema、controls、FULL-only closure、reserve费用或包，也不宣称独立实现接受。未来具名路线如获授权，要重核该候选源与数据、metadata/xattr和受影响资格，采用FULL-only隔离与前向pins，不能回写旧prefix共享包。本静态结论不恢复生产链。

## 5. 已接受的失败事实审计收据及完整 pins

以下相对路径均以bound worktree为根。前三类私有输入的已捕获范围及审计偏差仍保留；新root目录0700、文件0600/O_EXCL，已实读核size/SHA/mode。接受仅限失败事实审计，`failure_audit_accepted=true, production_accepted=false, Q_triggered=false`。不是B1接受、PG交还或新的生产准入门。

| 工件（私有目录内） | bytes | SHA256 |
|---|---:|---|
| `v25-m1-b1-prefix-failure-root-acceptance-20261114-01/ROOT-PREFIX-FAILURE-AUDIT-ACCEPTANCE.json` | 3979 | `126c57d7ffeb9a87b9d7b3fffc695a28afb8717b68f5b870a3e810e46811265d` |
| 同目录 `ROOT-INPUT-PIN-VERIFICATION.json` | 6049 | `54c7c0dfdf6d4742d12c20d33b7a58c64af8d8903bd08b1ddfffde5b42d15028` |
| `v25-m1-b1-original-prefix-independent-20261114-bf4lrecd/actual-failure-avzqf8pb/final-01/FINAL-RECEIPT.json` | 4584 | `e12233a7304b1753b8ff83072669e2f154d818858cc09cbcf4e3d0ffd57c1978` |
| 同final-01 `ORIGINAL-CHECKLIST-VERDICT.json` | 229970 | `4dbd7506971ee584ae28a543119005f8d2f4da2803394e1bbeb8e077c3bfeda7` |
| 同final-01 `ORACLE-INPUT.md` | 4559 | `4637d43852f1f2e2f7e3e0fd27f6e4c57b898b0e4c545ab657e1a82a4bb633b4` |
| `v25-m1-b1-dp3-prefix-runtime-20261114-01/delivery-01/DELIVERY.json` | 237449 | `7531e5d2d2442af202023586b585c28060f452136aae843db389a8757c74fb89` |
| 同delivery-01 `SEALED-MEMBERS.jsonl` | 135659862 | `12bfb2f1ed12d68ed726592ecc686ef29768b7f3f5412410d2d5f53222286704` |
| `v25-m1-b1-consume-static-schedule-20261114-sixf5766/REPORT.md` | 6514 | `38db1ca01bb8d5762ad41f08dcbab75aef3c2b875e456c88cb2ca68a4140c305` |
| 同静态目录 `SCHEDULE.json` | 30214 | `857fe034ace3a0e32bebe7455abbc9d70f8c11bb35de2b1ad17384b6da32aea5` |
| 同静态目录 `C01-CALLEE-EFFECTS.json` | 6690 | `d87c7a42e395ee74d8191eb25c3e693cf9069bf95f9f635698d37e68914d5d3f` |

上表私有目录均在 `prompt-exports/` 下。原sealed成员29684＝26185regular＋3499directories、0symlink，logical2715179309 B；全量验证责任在原独立审计。root输入收据的10项pins all_match，不扩大为root全量成员复审。新收据明确PG原值不变、无重试/launch、FULL false、release false、M1 INCOMPLETE。

## 6. 收尾状态及原范围外路线

1. WP1/DP2历史静态接受保留；FULL缺陷及前轮错误前提由本文件前向限定，不改旧接受。
2. WP2原fresh278已失败且独立拒绝；失败事实审计接受。P链STOP，Q NOT_TRIGGERED；FULL1/FULL2仍LOCKED、未启动且原合同不可达。
3. WP3未release。B1 UNVERIFIED、M1 INCOMPLETE；不把失败收尾当完成milestone，不Git提交/推送。
4. prefix operator `E3150BB0-724C-4897-8990-57311B630084`、独立审计 `918DA732-B3DC-4022-A269-135A3509E4BC`、静态调查 `035F4C27-4B6F-49A5-B999-984FCFD9BEBD`、映射作者 `4EA570FE-067A-4368-8E79-735598932F58` 已逐个poll确认为Completed，无待答交互。

若要继续生产，必须先对具体改变的合同项另作具名修约：允许writer/evidence/resource-only UNKNOWN触发Q将改变§4.4/§8并承受未排除风险；新增P机会、候选/重试/finite或提高RSS等预算分别改变原机会/预算边界。修改一项不自动修改其他项，也不赋予FULL或release资格。原失败、原UNKNOWN及PG责任不能因此被追溯改写。当前不实施这些路线，不再自动派发。

本次收尾只新增本裁决与两份窄root收据，并更新可变 `v25-m1-b1-execution-progress-2026-11-14.md`；原计划、冻结remaining-gap、旧对账、DP2/运行原证、源码/recipe/lanes-v05及原四处tracked修改保持原样。冻结remaining-gap仍16218 B / SHA256 `0c458c0016bc618d3553d65cfb844598e1c930a13ac3d593c5e18ff61fe7dab9`。
