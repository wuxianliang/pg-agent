# B1 q04 原生取证定向修订与收尾

用户持续授权推进直到B1通过；沿用已接受3GiB及容量、时限、原B1义务，不Git/main、不进入B2。q03 FAILED_NOT_QUALIFIED且机会已耗；不得向其runtime补写成功或再次执行cleanup/remove-failed。

**Oracle reconciliation**：group `E4C60C7D-7992-48D7-9D82-09DDF06C47BD`，1/2完成。Astra `new-chat-oracle-2-2FD532`完成；Opus `new-chat-813873`因provider content_filter失败，不作为同意。两lane及End-of-group已完整读取。导出`prompt-exports/oracle-plan-2026-11-15-095844-new-chat-813873-547c.md`28987B / `4baf524b55fa19fd4b9c5373c7c3b31a090795680902638f6c4ab3b6499e9e4c`。以下库存涵盖完成lane全部实质主张；未完成lane无技术主张。

R=`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/`。
E1=独立`R/independent-q03-failure-89fd-08/Q03-FAILURE-RECEIPT.json`23997B / `5d42c83de0c593b9001e9c9d721fe8a8286e9b19613b30728efd21adc2b59e85`；root核33pins，其中2个真实追加日志按已记录snapshot prefix核验（最初整文件比较失败保留），签`R/ROOT-Q03-FAILURE-DISPOSITION.json`1397B / `20a62efcd862ff75b8ad0c804a1438204343baff11bb797d6340c09306ba0f7d`。
E2=源码/真实trace/原生L131附件`R/q03-capture-failure-analysis-01/ORACLE-ATTACHMENT.txt`93332B / `f5fdd4414638c0e0386e295d7e1f9bb2ee74f8fc2b93bc275cc3e32fba7dd568`。
E3=原living plan及setup04、V3、EP01、实际双上下文准入、capture静态接受。E4=production delta map v2及原prefix接受。E5=用户持续授权。

## 裁决逐项对账

所有来源L2指完成的Astra lane，章节对应导出。

| ID/来源 | 主张及核证依据 | disposition |
|---|---|---|
| N01/L2§2 | PRE continuation actual0、arm0、真实cancel；E1/E2原生关联。 | accepted |
| N02/L2§2 | L131合法旧JS在epoch筛选前strict_json导致capture1，未到write_exclusive；E1/E2源码及trace。 | accepted |
| N03/L2§2 | cleanup先claim后failure守卫，未进入身份/信号；E1/E2。 | accepted |
| N04/L2§2 | child97/waitpid、owner93及stopped/run1/GONE/空组/bootout0/absence113已由最终E1闭合，remove-failed2仅失败移除。 | accepted |
| N05/L2§2 | q03缺正向POST/finish/7/17/check，不合格、不退款；root已签失败处置，B1仍未过。 | accepted |
| N06/L2§2 | 干净fixtures与只验pins的PREPARE漏真实混合历史；缺可执行外部失败writer，修这两域而非重构V3/生命周期。E2/E3。 | accepted |
| N07/L2§3.1 | 采用显式call_id索引作selector而非认证；固定schema/QID/setup/admission/phase/role/request/continuation闭集、每phase O_EXCL。E2现关联器接口。 | accepted |
| N08/L2§3.1 | 外层JSONL/prefix/source严格，内部JS不全解析；先source/epoch再选ID；cancel仍全snapshot唯一。E2 L131及cancel_pair。 | accepted |
| N09/L2§3.1 | 选中请求严格name/namespace/literal/完整参数/重复键，输出唯一及原生真整数exit/负值，不能吞错。E2 native_result/output_for。 | accepted |
| N10/L2§3.1 | continuation显式有序ID、同session/空chars/次数/时序/终态；仅submit可明确running；arm/checker/host全部同源迁移。E2 PRE实际continuation。 | accepted |
| N11/L2§3.1 | 单snapshot O(B)索引，无跨运行cache；不扩任意JS解析/eval；E2扫描重复根因。 | accepted |
| N12/L2§3.1/5 | call_id不能证明无遗漏；需真实host派发turn/run有限范围及scope内未绑定/坏请求UNKNOWN，epoch内重复仍拒绝。原生日志是否有足够可认证provenance仍须只读实证；缺失不能静默跳过。 | unresolved |
| N13/L2§3.2 | failure-seal、failure-ready、cleanup-after-failure预置入口；最后exec原cleanup，6s/身份/TERM→KILL/无bootout和原claim不变。E2现缺口。 | accepted |
| N14/L2§3.2 | 失败reader仅用底层source/envelope/ID/raw，不依赖phase成功；底层join保留tool error，正向仍拒绝。E2 output_for现拒isError。 | accepted |
| N15/L2§3.2 | failure固定schema及QID/setup/authority/intent/release/raw/offset/monotonic，ACTUAL_NONZERO真值或UNKNOWN/null；actual0不可伪装失败退出，冲突/错身份不认证。E2 native契约。 | accepted |
| N16/L2§3.2 | raw/content先0600 O_EXCL+fsync，最后无覆盖原子发布FAILURE marker；部分写保留、无自动续写、不能半文件被glob接受。E2 COMMON.failures/put。 | accepted |
| N17/L2§3.2 | ready验证完整marker/raw/scope、intent耗、无cleanup claim含悬挂symlink、无正向receipt；仅root串行且O_EXCL保底；失败为吸收状态，q03不能补跑。E1/E2。 | accepted |
| N18/L2§3.3 | 一次45s真实transcript admission，固定原字节/行/continuation资源上限；仅文件读取及独立准入输出，不写Q/派发/查进程。E2真实日志缺口。 | accepted |
| N19/L2§3.3 | 准入核root/新target source快照；按旧q03scope/epoch回放L131/PRE/arm/cancel/capture1，不冒充q04事实；未来模板检查明确未验证未来call/exit。E1/E2。 | accepted |
| N20/L2§3.3 | 有限反例矩阵完整覆盖：历史/epoch后可证无关、scope内坏JS、选择坏JSON/重复键/动态/参数漂移、错epoch/source/namespace/重复、输出/continuation/session/终态、running/非零/负值、source替换截断append、failure部分写及claim、q03不PASS、真实CLI入口。E1/E2/E3已有缺口。 | accepted |
| N21/L2§3.3 | 最终代码seal→静态接受→真实准入→独立/root→authority→intent/release；未来receipt路径/schema可预置但不反向pin；consume机器核准入，不只文档承诺。E3已有forward DAG。 | accepted |
| N22/L2§3.4 | 新target、新q04 label/runtime/setup05；target108已有cancel，全日志唯一合同禁止直接复用。E2 cancel_pair已核。 | accepted |
| N23/L2§3.4 | 真实创建取得session/MCP/provider/worktree，idle非native可见性；原V3共享与EP01逻辑复用，新target/root各一次45s nojob+pair。E3原pair闭包不支持随意拼旧observer。 | accepted |
| N24/L2§3.4 | 复用身份/UUID/CS/生命周期/原prefix；只重绑定context/QID/label/runtime/pins，COMMON/observer/toy只必要绑定改动。E2/E3。 | accepted |
| N25/L2§3.4/5 | READY30/arm100/cancel120/PREPOSTfinish135/terminal175/total180/cleanup6/removefailed12保持；新索引/capture消耗原时钟，未证不可执行，不重置。E1/E3。 | accepted |
| N26/L2§4 | consumer map从manifest确定精确实际文件，reader/所有消费点/模板/issuer/consume/schema原子迁移；不按猜测路径扩大范围。E2/E4。 | accepted |
| N27/L2§5 | 新目录前向修订，旧格式仅显式readonly replay，不转为新runtime；新schema拒降级，放弃静态不返还机会；日志延迟/不完整UNKNOWN，不循环采样求绿。E1/E3。 | accepted |
| N28/L2§5 | 新工件计入真实容量，3GiB及F−R≥13958643712不降低；E3/E4。 | accepted |
| N29/L2§6 WI1/2 | 最多三项：失败处置/定向reader；新context+真实准入+一次q04；生产闭包及FULL/B1。实际资格未证，不能以静态/cancel/失败清理代替。E1/E5。 | accepted |
| N30/L2§6 WI3 | q04后按83出处join/final accepted字节生成生产包，真实foreground0+顶层terminal/formal、owner闭键/真实wait、I12 parents[6]/reserve；原prefix→完整替代FULL1接受→FULL2→原B1合取，不增生产机会、不Git/main/B2。E4/E5。 | accepted |

## 执行工作项

1. **reader与失败入口定向修订（大）**：先只读验证N12真实host provenance可用性，再实现所有关联消费者、失败入口、有限控制/真实q03语料回放。完成标准：L131不阻断正确关联；相关坏/重复/不完整仍拒绝；真实PRE/arm/cancel/capture1精确重放；先raw后marker、ready前不耗cleanup；不改q03。N12未实证前不虚构字段或先发资格。
2. **q04 context与资格（大，依赖1）**：新target真实创建/两角色各一次nojob+pair；新setup05/capture闭包及一次45s transcript admission，独立/root接受后具名一次authority/intent/release。完成标准：原hostcancel、wait7/17、GONE/空组/移除/真实退出及全部期限独立/root接受。失败继续证据驱动修订，不预发q05。
3. **生产与B1（大，依赖2）**：按已接受production map实施foreground/formal绑定、新reserve并接受，完整替代FULL1接受后FULL2，合取原prefix及全部原B1条件。完成标准：真实B1 release及收尾工件完整；保持M1未宣称完成。

## 进度

- [x] q03独立失败审计及root处置。
- [x] Oracle完整对账；1路完成、1路无技术结果。
- [ ] N12派发范围原生provenance实证。
- [ ] 定向reader/失败处理及有限控制独立/root接受。
- [ ] 新target/context准入、setup05/真实transcript admission接受。
- [ ] q04实际资格独立/root接受。
- [ ] 生产包/foreground/formal/reserve接受。
- [ ] 完整替代FULL1、FULL2、B1 release。
