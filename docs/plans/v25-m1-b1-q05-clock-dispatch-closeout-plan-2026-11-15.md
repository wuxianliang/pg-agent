# B1 q05：跨进程时钟与预装派发收尾计划

**Oracle reconciliation**：group `81D4D974-C133-4768-8F9F-AF2C796AACC1`本次续问1/2完成；Astra `new-chat-oracle-2-DEDD0F`完成，Opus `new-chat-D91327`因content_filter失败、无技术主张。已读两lane及End-of-group。导出`prompt-exports/oracle-plan-2026-11-15-125556-new-chat-d91327-37b0.md`18323B / `f5323f40e26f65b3f942409230d5f41de7d674dc55843942a30fbfc1065ba1e7`。

用户持续授权直到B1通过，并按Oracle裁决修订。本计划另授**一项有前置条件的**`C01-CARRIER-QUALIFICATION-REPLACEMENT-05`，实际authority仍待新准入接受；不是q04退款或重试，不增加任何生产机会。B1仍未通过、M1 INCOMPLETE，不Git/main/B2。原冻结计划/失败/包全部保留。

R=`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/`。物理worktree及HEAD仍为`rp-worktree-v25-m0-baseline-68610da6-7baf963d`、`v25/m0-baseline`、`324ca7396b7f72ce5de8555766162bed618a630f`。

## 已核实际边界

E1：`R/independent-q04-failure-89fd-16/FAILURE-RECEIPT.json`15269B / `ded6512f2d254a3ae6daed25938503b43f4164a6146899197f20b9a64e23fa1d`；root核30直接pins，签`ROOT-Q04-FAILURE-DISPOSITION.json`1814B / `41a713b8f251d746d419e84e56d73b59520d3591f736b9a1fc4e942ad961c984`。q04 FAILED_NOT_QUALIFIED、CONSUMED_NO_REFUND_NO_RETRY。

E2：同目录SOURCE-EXCERPTS/CLOCK-CAUSE-ANALYSIS/NATIVE-JOINS。setup05 ROOT-STAGE:38/43及GATE:97改用time.monotonic_ns，COMMON:121/126/144仍CLOCK_MONOTONIC。intent96781375ns，PRE failure154294598944000ns，计算elapsed154294.502s；真实PRE进程仅0.079052667s。冻结Python3.9.6/darwin一次有界对照确认API原点不同，旧setup04原用一致API。root已核COMMON/GATE源码和原因分析，不推断历史offset、NTP、重启或RSS原因。

E3：真实wall相对consume完成：steer请求+16.104s、响应+16.508s、PRE开始+28.313s/终态+28.392s、target开始+28.990s。从实际intent创建区间计算target开始28.990–29.019s，READY30只余0.981–1.010s。各空档内部原因未被证明；仅修时钟不足以证明未来READY。

E4：PRE actual1后target首个no_failure actual1，未到bootstrap。无START/READY/cancel/managed identities；精确label只读print113。没有job故未cleanup/remove。TF01 actual admission与独立/root接受及OUTCOME ADMITTED_ACCEPTED继续成立；旧q04准入不能替代q05准入。

E5：原q04计划/accepted reader-02、V3/context/nojob pair、setup05静态及TF01 T14两路资源澄清；E6：用户持续授权及本Oracle裁决。原source750/closure46、Guardian、业务、PG不在修订范围。

## 完成lane全部实质主张对账

L2为本次完成Astra lane；失败Opus不作为同意。accepted是采用裁决，不代表尚未执行的控制或资格已通过。

| ID/来源 | 主张及核证依据 | disposition |
|---|---|---|
| C01/L2§1 | 前向新增q05一次、保留q04耗用失败/TF01接受，先时钟控制及新准入/preload；E1/E4/E6。 | accepted |
| C02/L2§2 | issuer/GATE三个API与COMMON跨域相减致假超时，静态缺实际持久intent→另解释器组合；E2源码/实际数值。 | accepted |
| C03/L2§2 | target因PRE failure入口拒绝、未bootstrap，不构成资格；E1/E4。 | accepted |
| C04/L2§2 | READY真实余量约1s独立于时钟回归，不能据此推断内部延迟原因或保证修复即成功；E3。 | accepted |
| C05/L2§3.1 | ROOT-STAGE两处创建时间、GATE当前时间恢复原clock_gettime_ns(CLOCK_MONOTONIC)，接口/schema/严格int不变；E2三实际调用。 | accepted |
| C06/L2§3.1 | COMMON now/elapsed/operation及全部期限不改；进程内相减可保留monotonic，跨进程绝对值必须原CLOCK_MONOTONIC；E2边界。 | accepted |
| C07/L2§3.1 | 沿intent/release→GATE→COMMON→observer/target/toy/backend清点producer/consumer/API，仅确证同类问题增修；不全局替换、不换解释器/历史换算。E2/E5。 | accepted |
| C08/L2§3.1控制1–3 | 扩展现有控制，冻结Python真实ROOT-STAGE consume写隔离fixture磁盘，退出后另一解释器真实GATE+COMMON，无真实时钟/函数/结果mock，仅隔离配置路径；不能接触真实Q。E2漏项与现fixture模式。 | accepted |
| C09/L2§3.1控制4–6 | 原共同clock前后采样包围读写，elapsed/deadline符合区间且真实globals；旧issuer/GATE同控必须拒，保留类型/倒序/绑定负控，READY边界用真实谓词不等30s，无job，整体45s不循环。E2精确原错。 | accepted |
| C10/L2§3.2 | 新setup06/qualification05/root-q05-capture-preparation01/q05-transcript-admission01及唯一新authority/intent/release/接受路径；旧runtime不迁移。E1耗用及硬编码范围。 | accepted |
| C11/L2§3.2 | reader算法复用但必要QID/runtime/setup/ADMISSION固定目录/schema字面绑定统一前向迁移，v3通用schema不升版；按真实引用图封反向pins，不预填未来事实。E5已有manifest/DAG。 | accepted |
| C12/L2§3.2 | 同target48/MCP06DE/provider01a1dcf9/worktree可复用；需核source连续性、idle、全snapshot无cancel前提，不新target/不重复pair；E4无cancel、E5已接受context。 | accepted |
| C13/L2§3.2 | 旧V3/context原事实有效，旧q04 label观察不冒充q05；新静态接受列映射，q05实际absence由原submit处理；不符即停、不改pin伪等价。E4/E5。 | accepted |
| C14/L2§3.2 | q05新真实transcript admission一次，新source/setup绑定；TF01仅q04历史，不替代新epoch/接受。E5绑定合同。 | accepted |
| C15/L2§3.2 | 复用TF01目录前置/旁路O_EXCL占名额/45s/独立root/不退款规则，operator预建空0700目录；资源仅free/actualbytes/固定caps，不需admissionR/不判生产门。E4/TF01裁决。 | accepted |
| C16/L2§3.3 | consume前完整最终submit预装到target，nojob/noQ写/不查进程/不启动等待程序，target ACK关联QID/setupSHA/literalSHA后idle；非READY证明。E3派发余量及E6批准。 | accepted |
| C17/L2§3.3 | 短触发精确两字段<QID> <setup-SHA>单空格，无说明；只选预装动作，真正authority/intent/release/GATE仍授权。E5原gate不可绕。 | accepted |
| C18/L2§3.3 | 匹配触发后下一执行动作是完整native submit，名称/namespace/literal/类型参数仍严格；错/重复不得再次submit，独占claim/duplicate拒保留。E5严格reader。 | accepted |
| C19/L2§3.3 | 新host-steer验证迁为preload pin+短trigger+完整native调用，rootsteer→deliveredmessage→turn桥保留；定位真实consumer，不自述替代、不放宽任意文本/JS；错QID/SHA/缺preload/错turn/重复/参数漂移控制。E5已有原生桥，具体接口由实施清点后核。 | accepted |
| C20/L2§3.3 | 所有渲染/preload/ACK/失败/索引/命令consume前完成；consume0下一动作短trigger，再立即PRE、不等submit完成；各native call_id独立，不合并自报成功。E3/E5。 | accepted |
| C21/L2§3.3 | 不新增context probe/调度资格；ACK不是未来时延保证，q05实跑仍须READY30；接口不能实现则consume前修具名冲突，不能退回长消息赌博。E3/E6。 | accepted |
| C22/L2§3.4 | root按条件可签q05新授权无需再询权，旧failure new_authorized=false原字节保留，由新裁决前向增加。E1/E6。 | accepted |
| C23/L2§3.4 | consume前具名修复及受影响闭包，冻结不覆盖；admission派发后失败/UNKNOWN停不重发；intent后任何失败/部分/0bootstrap/迟到均耗用，不自动q06。E1/E5及新裁决。 | accepted |
| C24/L2§3.4 | 可能已启job才按原failure-ready/有身份cleanup6/removefailed12；失败处置不等于正向资格，必须实际双接受才生产。E5既有安全边界。 | accepted |
| C25/L2§4–5 | 仅新私有包/受影响模板与seals/新plan进度，原业务/Guardian/source/PG不改；旧时间戳不换算，旧q04活动组合必须拒，删除不恢复机会。E1/E2/E5。 | accepted |
| C26/L2§6 | 最多三工作项：一致修复静态接受→preload/准入/唯一资格实际接受→生产闭包/FULL1/FULL2/B1；3GiB、生产F−R/guards、展开规则及机会不变，不Git/main/B2。E5/E6。 | accepted |

## 三个工作项

1. **WI1 时钟与预装协议一致闭包（大）**。FFD实施新setup06/capture包，三处时钟修复、有限实际跨进程控制、consumer/模板/预装bridge/目录准备/反向pins及完整派发失败命令；89FD/root一次定向静态接受。完成标准：三个API精确统一；真实磁盘producer→另解释器GATE/COMMON通过、旧组合拒绝；preload/短trigger实际consumer明确且必要反例通过；旧域精确复用；无循环依赖/未来伪值；未执行真实preload/admission/qualification。依赖E1–E6，无并行修改同包。
2. **WI2 新准入与一次q05（大，依赖WI1）**。root实际预装完整submit，保存原生request→delivered→ACK关联并核target idle；原UID固定目录/输出槽位/输入/source检查、一次占位后新45s transcript admission及独立/root接受。所有命令备齐后authority→consume0→立即短trigger→PRE并行→原arm/cancel/capture/post/finish/terminal/remove/check/HOST闭合。完成标准：READY30及全部原身份/时限/child7/owner17/GONE/空组/移除/原生真实退出独立/root接受。失败严格停、保留、无退款/自动新机会。
3. **WI3 生产及B1（大，依赖WI2）**。沿已接受83项production map闭合独立foreground真实退出、formal/top-level、I12布局及新reserve；prefix已接受不重跑。完整替代FULL1按原全域实跑接受后FULL2，再原B1全部谓词合取release及收尾。完成标准：实际完整B1 release；source750/closure46候选不变、原284commands/6634requests/607obligations/6679assertions及PG/AFTER等义务不削减；不宣称M1整体完成。

## 不变量与派发约束

- q05限定host48F6C490-0548-49A8-9908-6CF2373570DC / MCP06DE3F14-04DB-4739-B119-E956BD854AB9 / provider01a1dcf9-d27c-74b2-ba4b-946c4dafca20；精确source/idle/no-cancel核后复用。
- READY30、arm100、cancel120、PRE/POST/finish135、terminal175、total180、cleanup6、removefailed12均不变；CLOCK_MONOTONIC是共享绝对时间域，不通过重写起点求绿。
- root consume0之后不插解释、工具诊断、长消息或文档写入；下一动作短trigger，随后立即PRE；正常阶段各真实退出终态获取后再下一phase。
- 私有目录0700、文件0600、O_EXCL/no-follow/fsync，所有原失败/历史seals保留。新实际产物由真正动作产生，不预造call/epoch/exit。
- 原production 3GiB及F_launch−R_unmaterialized≥13958643712、8/6/5.5GiB运行guards、FULL1展开到FULL2独立审核结束保持；只读admission不评估生产门、不借旧R/floor/R0。已物化工件体现在后续F，不重复扣reserve。
- 进度写入既有`docs/reviews/v25-m1-b1-q04-execution-progress-2026-11-15.md`，本计划被引用封存后保持原字节。
