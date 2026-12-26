# B1 finite diagnostic facilities / FDS-1 Oracle reconciliation

**Oracle reconciliation**：两路均 completed，已读至End of Oracle group，无缺路。group `DA1384E3-DD76-48CF-9BBA-A0337E849594`，L1=`new-chat-921CAF`，L2=`new-chat-oracle-2-E01A46`。本次为新增诊断设施的一次有界 review 及实际 finite-space 阻断裁决，不重开 P/external review。

Export：`prompt-exports/oracle-review-2026-11-13-215500-new-chat-921caf-b6ee.md`，root实算14045 B / SHA256 `dbcbd6dd36df5fe1b22cbba8fee1dfe1bdb4a5a58e3b270d43e3841589f35fc9`。前一技术选择与原FAIL仍见 `v25-m1-b1-i2-resource-block-oracle-reconciliation-2026-11-13.md`。DP2 BLOCKED / I3 LOCKED / Q_eligible=false，未签ROOT-ADMISSION，唯一full child未启动。

## 已核事实

root在调用前核worktree/HEAD及selection；review git summary2026-11-13/2144仅是未跟踪历史索引，不是原生产代码重新review。附件是private corrected recorder、controls、recipe、qualification/space收据与stage controls。root本轮读完整repaired recorder、原CleanupTarget的inspect/send/gone分支，核下列主张。Oracle仅审文本，未运行或自行算SHA。

- 原D-A recipe204460 B/`806831e105ad91bdb4fb0837b8f6c130c5e78c735be655ac1f6c299e8e12a792`仍封存。
- repair01 recipe204479 B/`cf4539742f2b134892bb202a2da1e58577c1d75327e705dc9b73d571c1375a22`明确只替私有recorder pin。
- repair01 recorder15435 B/`68b37ee9b9f4b563a9f2c126ec685b9f4ceeb3d893c1cc9e3c2cd488f99089b2`；delivery3185 B/`04a9074e3fb868888e6f39d006bdd87d6f0a3060706268b0449c27e2c196bd61`。6新负控与18原recorder控制实际exit0。
- qualification01 root已核60-file index，原full B1Inputs+same-approved-binding、bounded R4实际exit0；source750/`2b06941289baf37a8c1ccda1054e28b2516639967cc237f959556d8dc7597557`不变。
- space receipt保持UNKNOWN，353261128 B仅逻辑必要下界，APFS历史allocation/块取整非新上界。

## 全部实质主张对账

| ID | 来源 | 主张 | 核证及理由 | disposition |
|---|---|---|---|---|
| F01 | L1,L2 | 旧三项修复已新增完整known集合/逐行deadline/wait前后wall条件 | root读repair01 complete_final_members/run；6小控制支持原三处修复 | accepted |
| F02 | L1,L2 | phase插桩未发现重排或新实质问题 | 当前lifetime与31controls/exact1986-byte inverse已核；无需无因重复phase控制 | accepted |
| F03 | L1 | recipe回执806与附件68b37构成未登记冲突 | 806是原D-A冻结版本；修订cf453的delta/delivery明确登记新pin，root调用前已算两者SHA；两版本历史并存并非冲突 | rejected |
| F04 | L1 | main未强制运行中的__file__匹配recipe execution pin，应补缺pin拒绝控制 | root读main仅遍历pins未核self成员，虽root命令可正确选择，显式闭合有价值 | accepted |
| F05 | L1,L2 | 当前recorder没有disk判据，签admission前应闭合finite空间合同 | run/LIMITS仅RSS/CPU/wall；space receipt未知，不能仅布尔改true | accepted |
| F06 | L1 | recorder TERM/HUP可留下新session child仅受CPU限制，应handler进入cleanup，工具期限覆盖300+5 | root读无handlers；新增私有处理且不延长workload/cleanup，SIGKILL无法handler不伪承诺 | accepted |
| F07 | L1 | RSS的ps观测与随后identity时间戳有差，记录ps前后区间 | root读measure时间戳在identity后；区间仅诊断定位，无heap归因 | accepted |
| F08 | L1 | individual复核遇ABSENT也记error，可能假红 | root读member.identity_recheck分支；原生明确ABSENT是良性，reused/UNKNOWN仍sticky失败 | accepted |
| F09 | L2 | measure仅IDENTIFIED即接纳新known，未核native/ps PPID/PGID和已证父链，可接纳复用无关PID并误杀 | root读measure/run individual分支；静态竞态已证、无动态复现；必须修，parent链不能裸PID证明 | accepted |
| F10 | L2 | escaped成员UNKNOWN未sticky，后续ABSENT可洗成接受 | root读循环重建final_members且UNKNOWN不记error；应记首次失败/抑制后续信号、不得恢复qualification | accepted |
| F11 | L2 | target.gone可能来自signal ESRCH，不能代替final non-NULL EMPTY enumeration+killpg0 ESRCH | root读CleanupTarget.send设置gone及inspect早退；private需显式fresh最终见证、在deadline内reap/全成员ABSENT | accepted |
| F12 | L1,L2 | 当前不得admission；仅改private recorder/controls/recipe，不改shared process/P/frozen | 明确设施缺口，不是生产修复；旧receipt全保留 | accepted |
| F13 | L1,L2 | finite-space必要下界不等于上界，原UNKNOWN和生产reserve公式保持 | 已核space收据；不可用旧free/历史allocated补值 | accepted |
| F14 | L1,L2 | 允许FDS-1“准入+运行停止”方法，不把待测payload allocation/metadata当finite测量前提 | 仅改变私有finite准入证明方法，原用户授权内；不替生产reserve、不保证空间充足 | accepted |
| F15 | L1,L2 | mandatory落地后紧邻Popen测同filesystem F_launch≥13958643712；free<8589934592或scratch≥5905580032停止 | 原13/8/5.5GiB常量；三域attempt/evidence/phases全覆盖、按allocated/inode去重，parent设备先验；不足不spawn不消耗full | accepted |
| F16 | L2 | 输出沿原合计33554432上限，有界drain保存实际前缀；超界失败 | 当前stdout/stderr直写无界；仅新增有限诊断失败条件，不放宽生产预算 | accepted |
| F17 | L2 | recorder需固定事件数/300秒/0.1秒与native schema支持的数量/序列化长度界，超界拒绝不能截断接受 | 解决recorder-growth实质缺口；native/row/byte边界在recipe列明，小控制实证，避免无界框架 | accepted |
| F18 | L1,L2 | sampled guards不能保证两采样间不跨阈值或外部writer不耗尽，ENOSPC/log失败UNKNOWN并清理 | 明确采样残余风险；root接受仅本次finite诊断该残余风险，非不可能ENOSPC/静态reserve证明 | accepted |
| F19 | L1 | 用353261128 B占5GiB余量比例说明充分安全 | 比例只有逻辑输出参考，不能量化APFS物理allocation或并发writer风险；不作为准入证明 | rejected |
| F20 | L1,L2 | 新增startup-low-free不Popen/跨device/free-floor/scratch/output或log界/ENOSPC/terminal failure负控；重跑受影响recorder/deadline | 各项对应新接受/故障路径；lifetime源码未变不重跑phase或重开P review | accepted |
| F21 | L1,L2 | root定向核证修复与actual receipts后可admit，无需再开generic Oracle轮；资格pins稳定则原输入/R4可复用 | 一次有界设施review已完成；不在同条件重试full；若新实质scope冲突另具名报告 | accepted |
| F22 | L1,L2 | 一full child启动消耗唯一机会；失败停止；finite成功不解锁DP2/I3/Q | 原决定与生产qualification链不变 | accepted |
| F23 | L1,L2 | 仅修改冻结producer/comparator/oracle、生产预算/空间公式或Q/验收义务需新scope | 本次FDS-1不能暗授这些改变，也不因常规私有修复再问用户 | accepted |

## Root 决定：FDS-1

采用两路共同空间裁决及L2的身份/最终证明修正，补L1 self-pin、handler、观测区间和ABSENT良性处理。授权private `facility-repair-02/`（必须absent）完成，旧D-A/repair01/qualification/UNKNOWN字节不变，source不变。同一实施agent负责耦合设施修正及小控制；到可review交付停止，不运行full producer。

FDS-1仅为唯一finite诊断的采样磁盘护栏合同：原13GiB启动、8GiB运行floor、5.5GiB新增三域scratch abort、32MiB输出cap、明确recorder事件与编码界；不能保证间隙不越界或排除外部writer。root在该有限范围接受这种采样残余风险。production F_launch-R_unmaterialized与其他原护栏/义务不变；原space UNKNOWN不回写PASS。新admission必须绑定新设施、FDS-1真实收据及适用qualification，不能仅置布尔true。

Done when：上述具体缺口全修，小控制实际通过、源/旧输入pins稳定，root逐项独立核证后才签单次admission；启动前空间不足/identity/pin/控制失败停止且不消耗full机会；已spawn后任何失败均消耗并停止。
