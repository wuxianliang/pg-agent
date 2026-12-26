# B1 收尾计划 Oracle 裁决核对 — 2026-11-23

**Oracle reconciliation**：工具状态报告2/2 Completed；L1（GPT，`new-chat-6DDD98`）全文完整至 `[END-B1-CLOSEOUT-PLAN]`，L2（Opus，`new-chat-oracle-2-8ECF24`）导出实质正文在§2.2第7项“只有 st”截断，没有结尾标记。因此只有1路完整方案，另1路仅可用已读取片段，不称双路完整共识。无需重发获取不存在的后文。

原导出：`prompt-exports/oracle-plan-2026-11-23-161626-new-chat-6ddd98-91c1.md`（工具返回main逻辑路径，实际在本worktree，不复制或改写原导出）。本表逐项覆盖已收到的实质建议；accepted表示规划采纳，不表示测试已通过。证据在同日调查文档及表列源码/原回执。

| ID | 来源 | 主张及核查 | disposition | 计划处理 |
|---|---|---|---|---|
| O01 | L1,L2 | 低空间身份/helper/环境工作先于18GiB，ROOT集成与空间处置是独立轨道 | accepted | 各自满足自身守卫；不启动PG，不旁路原入口 |
| O02 | L1,L2 | 冻结→有限修复→完整资格→PREFIX/FULL1/FULL2→独立验收 | accepted | 前级通过才推进依赖链，旧诊断不能拼成formal |
| O03 | L1,L2 | 当前HEAD/锁释放/2155+103未变及组件数字 | accepted | 本轮新hash复核；原统计保留NOT_ACCEPTANCE界限 |
| O04 | L1,L2 | 五栏分开：身份、运行资格、业务、资源清理、独立验收 | accepted | 各栏凭自己的真实回执更新 |
| O05 | L1 | 统一test_id/attempt/prerequisites/first_boundary/raw/cleanup台账 | accepted | 逐用例标到达状态，记录未定归因 |
| O06 | L1,L2 | 设计审计限一次约4h；架构重写进backlog | accepted | 审身份/功能耦合、阶段适用性、错误可观测性、资源拓扑，不以审计阻塞所有小实验 |
| O07 | L1,L2 | 现有六键ExternalBinding完整验证，不改历史pins | accepted | 原历史推导current，非device零改动，单previous/current epoch |
| O08 | L1,L2 | 完整binding含全部packages/restore/exact set/metadata，1443不足 | accepted | 验证器scope/readset实际通过才结案 |
| O09 | L2 | extra_files即9890缓存 | rejected | 实际catalog extra_files262，其中cache crate125；9890是冻结cache全文件数，三口径分列 |
| O10 | L1 | binding非device、缺包负控 | accepted | 新私有文档/隔离数据，不改旧包；负控正确reason由源码定位 |
| O11 | L1,L2 | F03先被loader前置拒绝，非已证明产品错误 | accepted | 直接抽核stderr及observe_main:457 |
| O12 | L1 | producer单变量main负向必须报final_main_source | rejected | 此reason在consumer validate_post_main_payload:728；producer observe_main为provenance/pin/path/type。不能强制错误合同 |
| O13 | L1,L2 | 用真实SourceLoader/capture正向见证；合成注入不等于真实helper | accepted | scratch见证可测生产API但注明scratch；真实helper由资格路径实测 |
| O14 | L1 | 无PG方式不可合法到达main时，延至获准helper而不造假见证 | accepted | 记录NOT_REACHED及具体前置，不无限试夹具 |
| O15 | L1,L2 | 保留consumer-final-main-source变异及错误loader负控 | accepted | producer/consumer两套目标分开，binding uid不算F03 |
| O16 | L2 | F03之后failure-hook/real-import/RESULT未执行 | accepted | 精确目录核5个目标均absent，顶层49json不算通过数 |
| O17 | L2 | case() fail-fast是必须改的测试结构缺陷 | rejected | 用户要求批次间独立继续，不要求同一共享状态脚本吞错；用外部排程隔离，原脚本保持fail-fast，是否拆分待实验决定 |
| O18 | L1,L2 | F06先核实际worker/uv executable,prefix,argv,origins及clean_env | accepted | UV_PROJECT_ENVIRONMENT已在fixture；只读探针不得冒充实际helper |
| O19 | L1,L2 | uv可执行必须在clean_env PATH；不先改命令/追加变量 | accepted | fixture:55–69，实际helper链才能证明正式环境通过 |
| O20 | L1,L2 | ROOT286六草稿不等于已采用闭包；一次集成交付 | accepted | 保留原件，新forward package列真实采用角色及全部入口/读集 |
| O21 | L1 | ROOT287守卫含真实CODE C/H|cat/双wait/Native真迁入/七actor/32/64/8MiB | accepted | 已读ROOT287原文；实际行为未验证，资格不能由静态替代 |
| O22 | L1,L2 | ROOT可与诊断平行，正式采用需资格 | accepted | 表示逻辑独立；不自动并发PG/大scratch，不在本轮派agent |
| O23 | L1 | 原qualification wrapper/authority完整闭包 | unresolved | 本轮读disposition与草稿，未完整证明所有接口；列为首个集成交付义务，不臆造新入口 |
| O24 | L1 | 一轮合并修复+一次fresh复验 | accepted | 为收敛上限；允许执行包内独立批次继续，第二轮需新范围裁决 |
| O25 | L2 | 每根因最多两次、每阶段两轮 | rejected | 会扩大循环；采用O24的一轮，不把不同命名当新根因绕过 |
| O26 | L1,L2 | 补Guardian20、完整prior/A4等未覆盖 | accepted | 精确test清单取原CONTROLS-SUMMARY；组件不代替formal |
| O27 | L1,L2 | 直接逐个worker模式compile/prior/pure/a4运行可完成补测 | rejected | outer.main只compile-only/full；组件模式仍require_outer，无合法wrapper不运行、不扩CLI。已有qualification/PREFIX/FULL承担相应集成覆盖 |
| O28 | L1 | 批内原守卫失败停；fresh独立批次继续 | accepted | 证据poison/清理/共享输入错误不能吞；全局安全错误阻塞相关批次 |
| O29 | L1 | 旧PG终态不明则所有新PG永久停 | unresolved | 需区分保留失败责任与当前活写者/共同lease；先读已接受责任合同，未证授权共存则阻塞新PG，不将旧目录存在本身当活进程证明 |
| O30 | L1,L2 | 空间只查现有具体清单一次；无来源EXTERNAL_BLOCKED_DISK | accepted | 最多90min、不给出假回收承诺，不重扫全树/53待核，不删protected |
| O31 | L1 | 18GiB/原外围门/13GiB/freshF−R按域及同设备判断 | accepted | 18GiB是阶段目标，不抵扣不同测点reserve；每批fresh |
| O32 | L1 | free floor8GiB、maximum6GiB；诊断5.5GiB非已验证guard | accepted | 补充formal已有5.5GiB提前拒绝，见outer:1118/process:673；不再造一个formal guard |
| O33 | L1 | E11 lifetime/owned/inner各自4GiB，旧R不自动继承 | accepted | 有效修约适用域及不等号保持；collector拓扑变更要新资源证明 |
| O34 | L1 | PREFIX278/compile23/exit2独立验收，FULL284/6634/607/6679/6692等 | accepted | 引自r17合同及现行suite；须在最终lane reader逐项复核，旧数量不能取代新闭包检查 |
| O35 | L1,L2 | FULL1/FULL2逐次授权及独立/root接受，不自动串联 | accepted | 不消耗旧失败lane，不把两批partial合并 |
| O36 | L1 | A4必须435/24672/27，sealed prior含锁对 | accepted | regression/suite已核，独立PG smoke不能抵扣 |
| O37 | L1 | F03测试是唯一可明确指定要改的文件 | unresolved | 有修改理由但未做有效正向/单变量实验；计划列候选路径，不预判唯一修复 |
| O38 | L1,L2 | 未证实产品缺陷不先改产品；源改变下游重绑/重冻结 | accepted | 不改旧expected/角色/资源门/封印；当前文档也不替代候选source重新枚举 |
| O39 | L1 | 低空间1日、ROOT2日、修复1日等时间建议 | accepted | 转为上限而非保证；小验证2h首轮、ROOT1工作日初包、最多1日合并修复；实际命令沿原timeout |
| O40 | L1,L2 | 收尾不自动M1 COMPLETE/B3资格/新git授权 | accepted | B1与整个M1分别核矩阵；本轮只写文档，不commit/push |
| O41 | L2 | poisoned时不写result/failure-context | accepted | test_b1_contracts:97–111可核；外部排程保存真实退出，缺result不能补PASS；L2此句以后已截断，不补全未收到建议 |

首轮裁决：采用L1完整路线，结合L2已收到且核实的细节，拒绝producer错误reason、cache口径混淆、强制改case吞错、裸组件模式和按每根因/每阶段双轮修复扩张。保留ROOT完整authority/PG历史责任/F03精确落点为实施前有限证据义务，不把它们写成已完成。

## 最终设计评审核对

**Oracle reconciliation**：同组review两路2/2全文完成，均有 `[END-B1-PLAN-REVIEW]`，结论均Approve with fixes。此结论不补全首轮截断正文。导出为 `prompt-exports/oracle-review-2026-11-23-162715-new-chat-6ddd98-d2b4.md`。按要求仅做这一次最终设计评审，修订后未再次送审。

| ID | 来源 | 主张及核查 | disposition | 最终处理 |
|---|---|---|---|---|
| R01 | L1 | ROOT资格/fixture资格与最后才修复可能循环 | accepted | 分开Q-tool采用与Q-fixture新qid，首轮用冻结试验候选，不用尚未生成的final候选；两入口/产物具体pins在P0固定 |
| R02 | L1 | CLI三元组不是授权；file_record.read_bytes有整读成本 | accepted | 六键文档区分待审/具名批准；补完整读集与重复预算，当前声明层287行252387088B、最大124167145B，非完整restore总量；P1设2GiB RSS/300s/128MiB新写/32MiB输出/free8GiB，超限只阻塞该项 |
| R03 | L1 | main capture要求真实__main__globals，ENTRY_BOOTSTRAP独立namespace不够 | accepted | 原SourceLoader/capture/observe_main已核；scratch实际脚本正向，capture后仅变__file__路径，精确负向final_main_path；consumer main_source另测 |
| R04 | L1 | candidate_key包含driver path，跨fresh批不能强求相同字符串 | accepted | suite.candidate_key已核；按原reader区分跨批不变量与批内join，先核实际release规则，不造去路径归一化，不复用二进制凑键 |
| R05 | L2 | 全部前后缺陷共用一轮预算会在下游可达前耗尽 | accepted | 修订O24的初版安排：只有A前置与B下游实测两个明确窗口，每窗1合并修复+1fresh复验；A未解问题不得转B，B后新缺陷报阻塞，不是每根因/每stage无限双轮 |
| R06 | L2 | helper尾段应尽早独立执行而非等待F03修好 | accepted | 在P1新隔离进程以具名原函数或私有可审诊断副本执行可独立段；有依赖的仍NOT_REACHED，不随意从脚本截字节exec；原脚本整体通过须另真跑 |
| R07 | L2 | ROOT首包不能以未封存无限迭代 | accepted | 1工作日末固定hash，随后变更计A；无完整包就交缺口 |
| R08 | L2 | ROOT authority和旧PG责任应前置只读go/no-go | accepted | P0分别最多2h定位；ROOT无合同不继续整包，PG未证只阻塞新PG |
| R09 | L2 | ROOT未采用则P3全部阻塞；PG不允共存就连磁盘处置也不做 | rejected | ROOT只阻塞依赖它的新fixture/PREFIX/FULL；合法无PG控制及P1不依赖ROOT采用。资源来源报告亦可独立有用，不扩成全链停滞 |
| R10 | L2 | 仅18GiB差额未预算各批失败保留会重陷磁盘阻塞 | accepted | P2-D新增逐批分配峰值、reserveR、失败保留上界及下一批门；未知不填0，对应启动阻塞 |
| R11 | L2 | F06裸Python不能代表full worker bootstrap | accepted | full_entry_argv(layer=worker)源码已核，用批准temporary无PG payload并固定closure；无法合法执行则NOT_REACHED，不改bootstrap；结果不算Guardian/fixture资格 |
| R12 | L2 | P1不在Guardian内，不能提高运行资格 | accepted | 明示仅输入身份/测试环境诊断，P3仍真实资格，不把原wrapper要求用成全面旁路或额外统一门 |
| R13 | L2 | 有条件一揽子授权条款易被读为自动串联FULL | accepted | 删除该条，PREFIX/FULL1/FULL2各具名启动，FULL2在FULL1独立+root接受后 |
| R14 | L2 | 行号可能随修复失效 | accepted | 本调查及对账源码行号均基于未修改HEAD9f39dcda；最终计划以符号名为主，未来candidate需新pin |
| R15 | L1,L2 | 路线可接受但修正后才实施；未给运行通过结论 | accepted | 上述修订已落盘，不重新送审；本轮无新测试、PG、源码修改或git写 |

剩余实施义务：完整ROOT authority/实际资源几何/PG共存责任/最终reader跨批规则尚未实际验证，计划明确在有限前置工作中落实。没有把这些未知项转成已通过。
