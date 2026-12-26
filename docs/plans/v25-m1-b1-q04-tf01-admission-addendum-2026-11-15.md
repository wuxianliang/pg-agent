# B1 q04 TF01：目录前置修复与一次具名补充准入

**Oracle reconciliation**：group `81D4D974-C133-4768-8F9F-AF2C796AACC1`，1/2完成。Astra `new-chat-oracle-2-DEDD0F`完成；Opus `new-chat-D91327`因content_filter失败，无技术主张。已读两lane及End-of-group。前次group `FE5BE686-D5B8-4338-89F4-AF4D6D44E958`两lane均因失效selection在provider前中止，无技术主张；清空选择并重选真实docs后仅一次修正重试。

完成裁决导出：`prompt-exports/oracle-plan-2026-11-15-120916-new-chat-d91327-97ea.md`，16014B / `e096f4c628497b9d36d775bf3b9a12f8400a5785ffc3735cd27eb2096210f189`。本补充不修改被pin的原计划、协议、源码或seals。用户已持续授权推进直到B1通过并按Oracle裁决修订；无需重复询权。B1尚未通过，M1 INCOMPLETE，不Git/main/B2。

R=`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/`；D=`R/q04-transcript-admission-tf01-01/`。

## 实际失败与责任

原唯一admission调用确实发生：`call_e350074eafad48ba9539e9b5619bb904`，chunk `eb25c2`，native实际整数exit2，`ADMISSION_REJECTED_NO_RETRY`。固定`R/q04-transcript-admission-01/`缺失。ADMISSION.py:13调用只做lstat验证的directory；:14才计时和写claim，:17才读source。错误在计时/claim/source/epoch前；调用栈来自源码顺序重建，不冒充原生traceback。

E1：独立`R/independent-q04-transcript-failure-89fd-14/FAILURE-RECEIPT.json`13331B / `80c8fe8ef657e80ecc1f8f6a072a8d47876a84b45be830ca91bc70ff5661aee8`，FAILED_BEFORE_CLAIM；root核32直接pins，活日志按记录snapshot prefix。E2：同目录EXACT-SOURCE-EXCERPTS、NATIVE-JOIN及FILESYSTEM-FACTS；root已核精确源码。E3：setup05最终静态独立收据16140B / `e0f0ffebc00844395a29b19514fecbb923adf176872212123d1b1abc70f6876c`，root静态接受1806B / `b9a35e0d2a6299565dba96203035d9436b892c3e065dc95b952dd798038e15a2`。E4：既有冻结计划及PROTOCOL；E5：用户持续授权。

静态控制覆盖了gate、模拟组装、无效CLI及renderer，却遗漏真实输出父目录前置。producer/root/独立审核均保留原记录；不把静态接受改写为实际成功。原admission调用额度已使用，缺claim不自动退款。q04资格机会消费点是ROOT-STAGE.py:41的invocation-intent；尚未到达，故资格机会未消费。

## 完成lane实质主张逐项处置

全部来源L2为完成的Astra lane。无其他完成lane；不得将Opus失败视为同意。

| ID/来源 | 主张、已核依据 | disposition |
|---|---|---|
| T01/L2§1 | 保留失败及冻结source/setup/binding，另授具名一次补充准入；E1、E4、E5，原调用不抹去。 | accepted |
| T02/L2§1 | 仅环境目录修复，无代码/路径/模板/target修订；E2固定路径与目录验证。 | accepted |
| T03/L2§1 | 只读指只读transcript，允许既定准入/处置证据写入，不写Q；E2源码。 | accepted |
| T04/L2§2 | 失败在directory、计时/claim/source前；native exit2与源码顺序相符，不声称traceback。E1/E2。 | accepted |
| T05/L2§2 | 原admission调用已耗，q04资格未耗；缺claim不授权重试。E2两不同边界、E4。 | accepted |
| T06/L2§2 | TF01为准备/静态覆盖漏项，directory拒绝符合合同；E1控制范围、E2。 | accepted |
| T07/L2§3.1 | root/operator同OS UID负责预建/核验/串行派发，不sudo；独立/root核真实结果，reader/issuer职责不变。E2/E5。 | accepted |
| T08/L2§3.2 | D内新增DISPOSITION/PREPARATION/OUTCOME，原输出目录不变；三固定schema、资格ID/attemptID/UTC/pins/真整数，未来事实不预造。E2固定路径和现pin合同。 | accepted |
| T09/L2§3.2 | PREPARATION为O_EXCL/no-follow/0600/fsync的一次性占位，创建即占补充名额，中断不自动补发，部分文件不删除；复用已有无覆盖/目录fsync语义。E2 exclusive/atomic。 | accepted |
| T10/L2§3.3.1 | 核冻结输入/静态接受/commands/replay/controls闭包，固定pin与追加日志prefix区分；E1/E2/E3。 | accepted |
| T11/L2§3.3.2 | 核原Python、script、cwd、工具参数/同UID/context；source只stat/open不读正文，不能代替未来准入。E2 source前置。 | accepted |
| T12/L2§3.3.3–4 | lexists拒已存/悬挂链接，核父目录后仅mkdir固定0700目录，运行原directory检查并确认所有槽位为空；E2原安全条件。 | accepted |
| T13/L2§3.3.5 | authority/intent/release不存在，Q仅四预置项、两目录两stream为空；E2 ROOT-STAGE:33–35。 | accepted |
| T14/L2§3.3.6 | 新工件真实容量计入原账，保留3GiB及F−R≥13958643712；沿原终态/有限continuation、45s，无试跑/重置。E4；具体现场值待实际准备。 | accepted |
| T15/L2§3.3 | 准备记录真实目录身份/权限/空状态/输入pins，派发前再次核一致，root串行；E2 lstat/open race合同。 | accepted |
| T16/L2§3.4 | 原literal参数不变，新epoch只来自真实source，session_id非exit0，只继续同session；E2/E4。 | accepted |
| T17/L2§3.4 | 原准入及独立/root接受schema/路径不变，TF01关联放旁路OUTCOME，gate不以旁路代替；E2/E3。 | accepted |
| T18/L2§3.4 | OUTCOME只有真实int0且完整证据/双接受才ADMITTED_ACCEPTED；exit0但拒审为FAILED，真实exit保留；E4真实验收合同。 | accepted |
| T19/L2§3.5 | pin/context/消费痕迹、目录异常、占位写入失败、非零/超时/UNKNOWN/缺关联或拒审立即停；不删除/补写/采样重跑；无job故不调用资格cleanup。E1/E2/E4。 | accepted |
| T20/L2§4–5 | 新增addendum/三记录/目录及实际准入产物，保留所有原冻结对象；若具体变化要求改代码/路径/target则停止本修复并建立受影响新revision；已占位不回滚。E2固定断言及pin闭包。 | accepted |
| T21/L2§6 | 核锚→处置→真实准备→占位/现场复核/唯一派发同串行段→真实双接受/OUTCOME；无自动恢复派发。E1/E4/E5。 | accepted |
| T22/L2§6 | 后续仍authority/consume→q04实证→生产foreground/formal/reserve→完整替代FULL1→FULL2→原B1合取；不增原机会/资源/时限，TF01完成不是B1通过。E4。 | accepted |

## 一次具名补充执行

`qualification_id=C01-CARRIER-QUALIFICATION-REPLACEMENT-04`；`attempt_id=Q04-TF01-ADMISSION-SUPPLEMENT-01`。只额外授权原literal调用一次，内置45秒不变；不授qualification_launch或production。D与原输出目录0700，文件0600/O_EXCL/no-follow/fsync，旧失败及静态接受全部保留。

1. root创建D/ROOT-DISPOSITION.json（C01-Q04-TF01-DISPOSITION-V1），绑定原失败/native、source/binding/setup、静态接受、Oracle/addendum，固定输出路径，additional_invocations=1，资格/生产false。
2. 真实核完整固定输入、同UID环境及source元数据可读、Q未使用布局/未来文件缺失、原资源门；source正文留给真实准入。拒任何已有输出目录/链接；仅mkdir固定输出目录，原directory验证、空槽位观察。
3. D/PREPARATION-RECEIPT.json（C01-Q04-TF01-PREPARATION-V1）记真实观察、目录身份、处置及literal pin，状态PREPARED_DISPATCH_RESERVED_NO_RETRY。完整落盘即占补充名额；现场再核后只派发原ADMISSION literal一次，发生中断也不自动补发。
4. 取得真实原生终态；仅按已有有限continuation继续同session。非零/未知/超时即停保留，不删除、清空、再采样，无job不调资格cleanup。
5. actual int0候选交89FD/root按原schema接受，再D/OUTCOME.json（C01-Q04-TF01-OUTCOME-V1）绑定native及接受，状态仅ADMITTED_ACCEPTED/FAILED/UNKNOWN；不得预填未来值。程序0而审核失败仍FAILED且actual_exit保留0。
6. 实际双接受后才继续原q04→生产→FULL1→FULL2→B1链。新增文件计入后续容量，不把已物化文件重复扣减。

## 进度

- [x] TF01真实失败独立审计及root核验；Oracle完整对账。
- [ ] 前向处置与真实准备。
- [ ] 一次具名补充准入及独立/root接受、OUTCOME。
- [ ] 继续原q04及生产/B1验收链。
