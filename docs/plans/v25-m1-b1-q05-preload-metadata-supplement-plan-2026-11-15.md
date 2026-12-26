# B1 q05：ACK metadata 一次补充执行计划

**Oracle reconciliation**：group CABF1416-CAB5-4F59-BAF8-D6F577D8522D，1/2完成；Astra new-chat-oracle-2-FA742A完成，Opus new-chat-64538B因content_filter失败，无技术主张。完整读到End-of-group。裁决全文为`prompt-exports/oracle-plan-2026-11-15-135841-new-chat-64538b-336c.md`，26687B / SHA256 `e7f77aa02f54dae4c7dc8c82d398cacee05108bda08694832e759adca57aae08`。用户持续授权推进直到B1通过并按Oracle裁决修订。

## 证据与范围

R=`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/`。同物理worktree、branch v25/m0-baseline、HEAD 324ca7396b7f72ce5de8555766162bed618a630f。

E1：89FD `R/independent-q05-preload-failure-89fd-18/FAILURE-RECEIPT.json`，10063B / `180282aebfed5bc8ef24aca4f5d24e34b5910f9bd62b7a9ba08cb8c5d06f8970`；root实际复核20直接pins。真实check exit2/38416a不可转绿，旧旁路有claim、无raw/receipt；q05未admission/authority/intent/consume/job。
E2：同目录ACK-EXACT-DIFFERENCE与KEY-SOURCE-EXCERPTS，root复核PRELOAD.py:21–22，唯一ACK原生content另含annotations:[]和logprobs:[]；文字、phase/status吻合。原静态正例仅覆盖无metadata合成节点，导致漏项。
E3：旧冻结`docs/plans/v25-m1-b1-q05-clock-dispatch-closeout-plan-2026-11-15.md`及其已接受setup06/reader/时钟控制；原件保持。
E4：本次Oracle全文及用户授权；尚未执行本次补充，不宣称新静态或实际接受。

## 全部实质主张对账

|主张/来源|核证依据及采用边界|disposition|
|---|---|---|
|C01–C26/Astra旧主张逐项复核表|与E3冻结计划逐项一致；本次只前向更新setup/capture与一次具名补充，旧历史不改。保留每个原编号及原适用证据，不表示重跑或重新验收。|accepted|
|N01/Astra§3|E1已有claim/exit2且资格未consume；新增C01-Q05-PRELOAD-METADATA-SUPPLEMENT-01，一次完整替换预装和一次实际checker，O_EXCL占位后失败/UNKNOWN不退款。|accepted|
|N02/Astra§3|E2精确源码/原生差异；仅允许ACK单节点可选且严格空数组annotations/logprobs，其余字段/文本/身份/唯一性拒绝保留。|accepted|
|N03/Astra§3|E1/E2提供真实冻结语料；真实旧谓词失败、新验证全路径历史回放、旧ACK对新binding拒绝、四允许形状及所列负控必须实际运行；离线通过不是实际接受。|accepted|
|N04/Astra§3|E3绑定闭包；前向setup07、capture02、preload-supplement01、admission02，保留唯一qualification05；必须新ACK，完整反向pins/DAG无未来伪值。|accepted|
|N05/Astra§3|E1旧预装真实存在；同target一次完整替换说明及新三元组ACK；旧call/turn/pins仅具名历史例外，第三次预装拒绝，不新target/probe/cancel。|accepted|
|N06/Astra§3|E2漏项与E3旧接受；只做受影响闭包静态独立/root接受；实际入口、写入顺序、唯一性范围、引用方向须由FFD/89FD源码核实，不预称核验通过。|accepted|
|N07/Astra§3|E1/E4；新ready→唯一占位→一次替换预装→同调用完成→一次checker整数exit0/raw/receipt→独立/root接受；任何失败/UNKNOWN停，不重发。|accepted|
|N08/Astra§3|E1未做准入；仍仅原q05一次45s admission，固定admission02，双接受；不引入R/生产F−R，不回退admission01。|accepted|
|N09/Astra§3|E3原消费边界；静态/preload/admission三组双接受后authority→consume0→下一动作短trigger→立即PRE；intent创建即耗用，UNKNOWN不重发，可能job按原身份安全收尾。|accepted|
|N10/Astra§3|E3原不变量；时钟、所有期限、3GiB/F−R/guards、source750/closure46/Guardian/PG/生产义务不变，资格接受后才FULL1替代→FULL2→B1 release。|accepted|

Oracle§4文件表、§5风险、§6顺序是N01–N10的实施落点和失败边界，全部按上述编号采用；无另行扩大修订。未完成lane没有可接受或拒绝的技术主张。

## 三项工作与完成条件

1. WI1：FFD制作setup07/capture02及真实语料控制，仅变更N02–N05必要闭包；89FD定向独立审核，root核pins签静态接受。完成标准是N02–N06全闭合、全部实际命令/失败入口固定、旧活动绑定拒绝；不提前实际预装/准入/consume。
2. WI2（依赖WI1）：root执行N07唯一具名补充并双接受，再N08一次准入双接受，随后N09唯一资格全链。任何失败按原边界停，保留原件，不自动第二补充/q06。
3. WI3（依赖WI2）：沿已接受production map闭合真实foreground退出/I12/reserve，完整替代FULL1接受后FULL2，再全部B1谓词release和收尾。fresh278原接受复用；B1当前未通过，M1 INCOMPLETE。

## 固定边界

同host48F6C490-0548-49A8-9908-6CF2373570DC/MCP06DE3F14-04DB-4739-B119-E956BD854AB9/provider01a1dcf9-d27c-74b2-ba4b-946c4dafca20。资格QID C01-CARRIER-QUALIFICATION-REPLACEMENT-05；新固定路径和完整执行边界以本计划和Oracle原文合读。

保留所有旧冻结包、失败、部分工件；私有0700/0600、O_EXCL/no-follow/fsync。不改候选业务/Guardian/PG，不Git/main/B2。READY30、arm100、cancel120、PRE/POST/finish135、terminal175、total180、cleanup6/removefailed12不放宽。生产3221225472B与F_launch−R_unmaterialized≥13958643712B、8/6/5.5GiB保持。

本计划被pin后保持原字节；进度更新`docs/reviews/v25-m1-b1-q04-execution-progress-2026-11-15.md`。当前仅裁决已落盘，WI1待实施。
