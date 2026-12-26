# B1 DP2 future xattr 记账域修订 — 2026-11-14

**Oracle reconciliation**：2/2 lanes completed，无缺失，完整export读至end-of-group。group `AA2A7991-154D-4964-8EA0-87EF47F8DEB0`；L1=`new-chat-CDC5A2`/claude-opus-5-5，L2=`new-chat-oracle-2-8997A6`/gpt-6.1-sol-xhigh。export `prompt-exports/oracle-plan-2026-11-14-104837-new-chat-cdc5a2-3176.md`，26886 B / SHA256 `91df8698c746441a66a034df6252a80f9ff3de04a894818ed2be35b425feefcd`。

## 具体问题与核证

本条续接 `v25-m1-b1-reserve-method-amendment-oracle-reconciliation-2026-11-14.md`，只调整metadata记账域；source9691、HEAD324ca739不变，finite remaining0。实施私有 `prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/METADATA-FIELD-ISSUE.md` 保留。

root读 `m1_b1_identity.py:61–89` 和 `m1_b1_phase_facts.py:67–121`：names-list≤1MiB、each value≤16MiB，无独立total-values cap；capture保留leaf及所有ancestor maps。原域是有限但巨大的组合域，不是数学无界。现存祖先按实际bytes/SHA/device/inode取证，不套平台Cartesian上界；四个未来祖先及leaf尚不存在，不能从现存字节推断其未来值。实施报告X约11.7TB、重复序列化93X约1.09PB，为保守文法包络而非可达最大/物理界。本方法不依赖其精确系数，不将复算巨大包络新增为准入门；实际文件/重复字段/副本仍必须核。

## 实质主张与处置

E1=上述当前源码；E2=原supplemental reader原有read_json上限，当前完整调用链覆盖尚待实施/独立核证；E3=原§6.2/§6.3/G16及已采用方法修订；E4=用户已有按Oracle修订与顺序执行授权。Xxx为各lane本轮索引。

| ID | 来源 | 主张、核对与理由 | disposition |
|---|---|---|---|
| T01 | L1 X01；L2 X01 | xattr原域有限巨大，future maps不能由existing maps替代，capture字段不能省略；E1 | accepted |
| T02 | L1 X02/X07；L2 X02/X03 | 对确实受原1MiB整文件拒绝规则覆盖的metadata，B改为成功域B_accounting，不是原writer全域最大 | accepted，受覆盖核证前提约束 |
| T03 | L1 X03；L2 §3.1 | 原cap和固定成员规则运行前已存在，可前置收费，无需actual FULL；E2/E3 | accepted |
| T04 | L1 X04/X06；L2 X04 | cap须实际检查完整文件、超限/缺失必拒，不截断/跳过/警告；12core逐个证明调用链，不推定所有supplemental都覆盖 | accepted，具体覆盖待独立核证 |
| T05 | L1 §3.1；L2 X04 | cap按整文件包含所有重复capture/xattr；hardlink一次，独立副本/staging另计，不能给每capture再乘1MiB | accepted |
| T06 | L1 §1.3/§3.4.2 | “不会让一次本可成功运行因reserve不足失败/成功域充分保证仍在” | rejected：A/D物理分配仍经验值，writer临时行为未受final cap约束；成功路径仍可能因低估失败 |
| T07 | L1 X05；L2 X05/X09 | 本方法不是writer/物理allocation上界；放弃超成功域、xattr读取/构图/序列化临时行为/失败残留充分覆盖；超额/ENOSPC/证据UNKNOWN/lane机会风险保留 | accepted |
| T08 | L1 X07/X08；L2 §3.2 | C_metadata=max(B_accounting,A,D)，B仅声明记账域；A/D是测量非未来界，不相加/不乘系数，D噪声保留 | accepted |
| T09 | L1 §3.2 | 12个文件必须都为合法业务schema且通过xattr填充恰好1MiB | rejected强制要求：部分marker无xattr字段，容量fixture可不是合法业务schema；不得把它作为reader正控或真实capture |
| T10 | L2 §3.5 | 受cap对象用L字节容量测试形状，派生对象用有限包络，raw-xattr行用登记模板；标synthetic/cost-only，无producer/生产输出 | accepted |
| T11 | L1 X09 | 自动附加xattr的物理成本仅是A/D经验观察，不从一次布局推同类保证 | accepted，限定经验效力 |
| T12 | L1 X10；L2 X06 | postrun新增审计/index/delivery逐项计费，不能自动继承输入cap或因较晚产生而全排除；固定转换按真实serializer/成员/重复推导 | accepted |
| T13 | L1 §3.3 | uncapped raw future xattr一律BLOCKED，不提供具名替代 | rejected作为选定路线：对该精确子域采用L2额外经验模板条款并明确更大保证损失 |
| T14 | L2 X07 | XATTR-UNCAPPED-TEMPLATE-CHARGE-1仅限列出的uncapped raw future-xattr字段：existing实际maps，fresh-layout完整maps，按真实重复序列化，经验非成功逻辑界 | accepted |
| T15 | L2 §3.3 | 模板即使为空也不成为生产空值限制；此分支明确放弃合法成功输出xattrs被模板覆盖保证，其他非xattr未知不能借此豁免 | accepted |
| T16 | L1 X11；L2 §2 | X/76X/93X不入R、不新增系数审核门；真实文件/复制/重复实例仍核 | accepted |
| T17 | L1 X12；L2 §3.4 | 全部metadata改经验模板不是首选；优先原cap→有限转换→仅剩raw future xattr模板，保留更多可证成功逻辑域 | accepted |
| T18 | L1 §3.2 | 测量后写receipt即可删除测量目录 | rejected当前采用：保留原始测量工件/失败供独立核；其占用由后续F体现，不能把模板当未来输出扣费 |
| T19 | L1 X13；L2 X10 | 已有用户授权足以记录具名方法，不造泛化批准门；原reader cap必须原样已有，不能为收费新增验收限制 | accepted |
| T20 | L1 X14；L2 X08/X12 | writer/capture/reader/预算/Q/完整验收不变；不做TB布局/extra finite，不改source或旧失败 | accepted |
| T21 | L1 X15；L2 §6 | DP2/生产仍LOCKED，实施方法、库存、测量、reader/packages独立接受后才准入 | accepted |
| T22 | L1结尾；L2 X11 | 自述“本轮只有单路/不产生新双路” | rejected事实：tool envelope完整2/2；共同点与分歧已逐项记录 |

## 立即采用的记账条款

### XATTR-SUCCESS-DOMAIN-ACCOUNTING-1

仅对实际由原已接受read_json以完整logical≤1048576 B约束的必需metadata文件，采用整文件成功域L=1048576。core为4pins、7markers、1manifest；逐项证明原调用链、缺失/超限拒绝与完整字节比较。cap未覆盖的行不能套用，不能新加cap。

`B_accounting = max_t Σ L_f`，按阶段同时存在的独立文件计；同inode hardlink一次，复制与并存staging另计。整文件已包含所有capture、ordinary字段和重复maps，不额外给每map乘L。此条明确替代原universal-domain逻辑最大值要求；只对记账域成立，非writer预测。

### XATTR-UNCAPPED-TEMPLATE-CHARGE-1

只对库存中具名、未受cap且重新capture raw future-xattr的字段，按完整已有ancestor actual maps与metadata-only fresh布局的actual maps生成经验模板，保留所有identity字段和重复位置，不新增空值/长度限制。其B为经验收费形状，不标成功输出最大值；明确放弃该uncapped文件即使合法成功，其实际xattrs亦被模板充分覆盖的保证。

其他输出遵循原cap→可证有限转换→具名raw future-xattr模板。未知成员数/循环/其他字段仍须具体闭合，不能用模板条款抹去。

### 统一实施与保证限制

C_metadata=max(B_accounting,A,D)保持；每lane库存含P新增supplemental/index/delivery，baseline和已落地inputs不双计。fresh私有一次有限layout记录实际命令/exit、各阶段logical/unique-inode allocated/free减少；capacity-only对象不当业务正控。保留测量原件，模板占free而未来输出仍需扣费。

明确放弃：超原成功接受域的metadata写入、final长度未约束的xattr读取/构图/序列化/失败残留、经验模板未覆盖的合法future maps，以及未来物理分配被布局观测充分覆盖的保证。guard不能恢复这些保证，也不保证早于ENOSPC/证据写失败触发。失败可消耗机会，source/identity/poison/monitor/cleanup/审计要求不变；Q严格依原§8。

本修订不追认旧充分界成立，不改原源码、冻结、原reader谓词、预算、Q或验收；不构成release/launch。新库存与实际fee/pins、reader覆盖和其余DP2全部独立接受之前，I3继续LOCKED。
