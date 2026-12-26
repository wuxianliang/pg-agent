# B1 DP2 reserve 方法具名修订 — 2026-11-14

**Oracle reconciliation**：2/2 lanes completed，无缺失。本记录是在用户已授权“按照 Oracle 修订”且要求顺序实施DP2→生产链→release的范围内，明确采用具名证据方法变更；它不构成DP2接受或任何生产launch许可。

## 依据与输入

- worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`，source aggregate `9691f40530a9241365e44e8b86c3f880577271adb9a4b30cf7b3cdc8ac167615`，源码未改；完整finite已接受/remaining0。
- 原合同为closeout §6.2、R34、FDS-1有限域及 `v25-m1-b1-remaining-gap-oracle-reconciliation-2026-11-14.md` G11–G16。本修订不追认旧标准已满足，不重写旧UNKNOWN或失败。
- 实施session `4CCD3795-8D88-469E-B565-ED8ED0A98745` 已将缺口限定为payload future allocation依据，提出168787968 B具名经验计量替代；独立只读probe `6124A939-DF24-41B9-AEB0-01F391DDB9A3` 未在已查工件找到未来充分界。该检索不证明任何可能方法均不存在。
- root重读旧 `qualification-01/FINITE-SPACE-PRECONDITION.json` 1–42行，确认historical168787968和final158699520仅观察。root本轮实际stat当前expected inode219663637/device16777230：logical158695957、allocated158699520；W1R capture为167911424。两个时点差异不证明原因、未来峰值或生产可行性。
- Oracle group `AA2A7991-154D-4964-8EA0-87EF47F8DEB0`：L1=`new-chat-CDC5A2`/claude-opus-5-5，L2=`new-chat-oracle-2-8997A6`/gpt-6.1-sol-xhigh，均completed。完整export已读至end-of-group：`prompt-exports/oracle-plan-2026-11-14-103825-new-chat-cdc5a2-7f6a.md`，30748 B / SHA256 `33aa022cd5ee1a8f42f80fed25f96af23b8591dfac67b98310c9c6fbf77c4566`。

## 全部实质主张与处置

E1=原§6.2/R34/G11–G16；E2=原§7/§8/护栏与源码；E3=最新W1R result/本轮root stat；E4=用户当前和仍有效授权。Mxx/Nxx分别为本轮L1/L2原文索引。每行仅一种disposition；有冲突的推论拆行记录。

| ID | 来源 | 主张、核对与理由 | disposition |
|---|---|---|---|
| A01 | L1 M01/M02；L2 N05 | 接受payload168787968经验扣项作为明确修订；撤回旧L1“原合同已允许”解读。E1原标准未满足，不能说已获充分界 | accepted |
| A02 | L1 M03；L2 N04/N06 | 数值：logical158695957、aligned158699520、capture167911424、historical168787968，差10088448；payload单项最低free14127431680另加其余新增。E3与算术；仅是观察/记账差，不证未来峰或原因 | accepted |
| A03 | L1 M03/§2.1 | 两时点allocation差异证明“暂态超额”的具体原因/机制 | rejected：只能证两个时点不同，采用L2 N04限定 |
| A04 | L1 M04；L2 N07 | 放弃launch前payload实际allocated被reserve充分覆盖的保证，可能侵占baseline余量、触发停止并消耗lane机会 | accepted，必须披露 |
| A05 | L1 §2.2 | run/scratch守卫必能看到所有超额、因此不可能发生任何证据问题 | rejected：采样间越界/ENOSPC/清理或证据UNKNOWN仍可能；guard不能恢复充分保证，原失败规则严格适用 |
| A06 | L1 M05/M06；L2 N07/N14 | 原公式/护栏常量/源码/Q/完整验收不变，不以“金额小占比低”证明安全；disk失败Q资格仍只按原§8独立审计 | accepted |
| A07 | L1 M07；L2 §3.3 | 条款只对当前候选、固定payload身份、原writer/publish及登记filesystem；域变化不能自动沿用 | accepted |
| A08 | L1 M08 | 每lane结束记录原证据可得allocation对账；未来lane经验费用只增不减，缺逐文件样本则如实说明，不新增插桩、不新增追溯验收门 | accepted；如费额改变，新版lane reserve recipe/pin显式重新绑定 |
| A09 | L1 M09；L2 N09/N10 | metadata有相同物理不确定性，需独立具名方法，schema logical包络和实测均不得冒充APFS充分界 | accepted |
| A10 | L1 §4.2；L2 §3.2 | 完整metadata库存、实际serializer、路径转义、candidate/capture/stat/ancestor/xattr与原允许域必须逐字段取证；不凭方便新增生产限制 | accepted |
| A11 | L1 §4.2 | pin/manifest具体字段、计数、类型位数可直接按Oracle示例视为已核事实 | rejected：示例须逐项读当前源码核，不能替代capture完整schema或原字段域 |
| A12 | L1 M10/M11；L2 N10 | 逻辑包络仅在字段有原合同/平台适用界时成立；若xattr等未有适用界，具名BLOCKED，其他工作继续 | accepted |
| A13 | L1 §4.1 | metadata一律按max(4096取整logical,同类历史allocation)即完成方法 | rejected作为本次选定算法：不足涵盖完整布局/目录/副本；采用L2有限布局max(B,A,D)并明确经验性质 |
| A14 | L2 N11 | fresh私有域做一次metadata-only最大形状/生命周期布局，C=max(B logical生命周期合计,A allocated生命周期最大,D最大非负free减少观察)，不相加、不加任意系数 | accepted；原始命令/错误/对象/阶段全留，不能把缺值填0 |
| A15 | L2 §3.2 | D有并发噪声，非因果/未来界；测量模板占free，未来生产输出仍须扣费 | accepted |
| A16 | L1 M12；L2 N08 | hardlink同inode一次，复制的新inode另计；partial/final生命周期最大；已物化inputs不双扣，不复用finite业务产物代替fresh producer | accepted |
| A17 | L1 M13/§4.4.3 | 因独立审计postrun而把其所有新增输出移出R | rejected：延续G16/L2 N12，P新增supplemental/index/delivery逐项列账计费，不因postrun豁免 |
| A18 | L2 N12 | baseline排除（原6GiB ceiling/PG/A2/A3/W8等），新增域全列；D-A19/finite设施不进入生产清单 | accepted |
| A19 | L1 M14；L2 N14 | ftruncate/F_PREALLOCATE不能凭现有证据保证exact aligned allocation，不采用，不改writer | accepted |
| A20 | L1 M15/M16；L2 N13 | 用户已有按Oracle修订和顺序执行授权足以记录两个具名方法；不从peer文本推断用户批准，不造新笼统批准门 | accepted：授权来自E4，本记录承认保证降低，并非声称用户曾批准具体金额 |
| A21 | L1 §5 | root仅因重新分类“公式”可自设用户批准门 | rejected当前适用：本次明确方法修订已有E4授权，所有预算/数值公式/冻结/Q/验收保持；无新增具体scope决定 |
| A22 | L1 M17/M18；L2 N14/N15 | 不改源码/frozen/预算/guard/Q/完整业务接受，不额外finite；reader/包并行静态推进，DP2独立接受前不launch | accepted |
| A23 | L2 N01/N02/N03 | finite已完成；已查未找到非全称不存在证明；旧finite-space非当前生产自动判决 | accepted |
| A24 | L1结尾；L2 N16/§3.4 | 自称“本轮只有单路/无新双路文本” | rejected事实：tool envelope与完整export为2/2 completed，已逐路读完；两路对payload修约一致，metadata算法/新增postrun计费存在分歧并已裁决 |
| A25 | L2 N17 | B1/M1/Git边界不变，方法修订非release或新milestone；历史只追加 | accepted |

## 选定方法：立即采用，逐项实施核证

### PAYLOAD-EMPIRICAL-CHARGE-1

对当前9691候选、原写入/发布路径、登记device16777230上的本批fresh expected spill：count224813、logical158695957 B、SHA `c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849`；经验扣项168787968 B。partial/final同inode一次；若delivery复制则副本另记。该金额是历史观察记账，**不是未来充分容量界**。

明确修订原§6.2针对该对象的证据要求：准入不等式通过后，也不再保证未来实际分配已由reserve覆盖，不保证整个运行有足够空间。超额可能侵占baseline余量，采样间可能越界或ENOSPC；原guard不能补成上述保证。资源停止可能消耗唯一lane机会；FULL失败仍停止，Q只按原§8。业务/source/monitor/evidence/cleanup失败或UNKNOWN不获得豁免。

每lane启动前重新核域与实际F；域变化条款不自动适用。每lane审计记录原证据可得实际allocation；未来lane费用不得低于已采用费额及适用更高观察。无逐文件证据就记缺失，不新增监控、不伪造样本；费用更新需显式新版lane配方及pin，不追溯重选业务接受谓词。

### METADATA-FINITE-ACCOUNTING-1

独立登记有限metadata方法：完整库存包括4pins、7markers、manifest、目录、P新增supplemental/index/delivery及副本，core清单非总量上限。baseline、已落盘mandatory输入不双计；模板测量对象不等于未来业务产物。

1. 从当前源码与原允许域逐字段形成logical最大形状，含实际serializer/转义/路径/身份/capture/stat/ancestor/xattr/candidate/成员重复规则；原无界字段具名保留BLOCKED，不设置任意生产上限。
2. 新私有目录一次metadata-only布局测量，覆盖可同时存在形状及目录/发布生命周期。禁止producer、prefix、FULL或生产目录输出；仅静态serializer/文件操作。
3. 记录B=logical生命周期最大合计、A=测得allocated生命周期最大合计、D=最大非负free减少观察；采用C_metadata=max(B,A,D)。不同视角不求和；噪声/适用域/错误公开，不填零、不冒充未来界。
4. P新增postrun审计/交付增量仍计费；按实际规则列成员/大小/生命周期。不把整项移出账、不要求先有实际FULL。

两项均明确降低了“未来充分容量”证据保证，未改变原不等式：

`F_launch − (C_payload + C_metadata + C_other_new) >= 13958643712`

payload单项对应最低free14127431680 B，须再加其他未物化新增扣项；当前free观察不作未来收据。全部原start/run/scratch/abort及完整验收独立生效。新费用/域绑定由DP2独立审核后才可进入lane准入。

## 执行与完成条件

实施agent继续WP1，输出新私有method amendment、inventory/逐字段推导/实际metadata测量/每lane算术与pins、reader及三包闭合交付。旧草稿和UNKNOWN保持；新工件不改source展开规则维持aggregate。

协调者独立核清单完整性、schema与字段域、serializer、算术、观测适用性、postrun增量、副本/硬链接/物化与baseline去重，并核W2/W3、qualification复用域和reader/包。只有全部成立才签DP2。当前 **DP2未接受 / I3 LOCKED / B1 UNVERIFIED / M1 INCOMPLETE**，不得把本方法接受当作生产launch许可。
