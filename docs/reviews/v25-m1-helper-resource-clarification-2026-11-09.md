# M1-CLARIFY-HELPER-RESOURCE-20261109：legacy helper 资源与资格责任澄清

**Oracle reconciliation**：两条 lane 均完成，L1 `claude-opus-5-5`（`new-chat-CDA9B7`）、L2 `gpt-6.1-sol-xhigh`（`new-chat-oracle-2-D23807`）。group `50C30D53-A9B0-4301-9C9C-B70FAFC61EA6`。本次只处理 A2 review R11 新出现的调用上下文问题，不重复 A2 代码 review 或 P0/A1/PGNUM 裁决。采用下述有界责任澄清；**R11 执行验证未完成，A2/M1 INCOMPLETE**。

完整双 lane 导出 `prompt-exports/oracle-plan-2026-11-09-225612-new-chat-cda9b7-678c.md`，27614 bytes，SHA256 `905113a4a955530e2ebd586a845411bfe22fa382de64b07d99e9aeee93f4db11`；协调者完整读至 end-of-group。原导出内容不改，仅0644→0600，记录于 `prompt-exports/v25-m1-continuation-coordinator-20261109-01/a2-review-01/r11-clarification-oracle-01/export.json`。

## 1. 已核事实和证据身份

原 `v24/host/canonical.py:65` 的 `_freeze`、`:80` 的 `pg_jsonb_text` 递归方式不同；`descriptor_digest` 还包含最终 UTF8 编码。`registry.py:122/187` 的 adapter/v1 tool constructor、`:419/456` 的 match_tool/match_pin 分别有不同的校验与调用顺序。match_tool 的 adapter 分支现场构造 v1 ApprovedTool。上述路径不捕获 RecursionError；无 `.reason` 时必须记录 null。`from_descriptor` 和 `from_manifest` 的特定捕获保留，不能把本澄清扩大为取消其正常拒绝。

两批观察是不同运行，不能合并条数或假定阈值相同：

- pair：`prompt-exports/v25-m1-a2-20261109-01/review-repairs-01/r11/`，2178条观察，padding 0/1/8，issue.md/selected.json/observations/及run/全部保留。
- 协调者独立：`prompt-exports/v25-m1-continuation-coordinator-20261109-01/a2-review-01/r11-independent-02/run-01/`，1436条，padding 0/8，固定 CPython3.12.11、recursionlimit1000；OS拒网、owned group/30s、exit0、group_gone、所用源码/工具 before=after。stdout198236 bytes/SHA `cb7212d5b7efcaee6eda264475ff4e9d5e657bb1eda8b1147f8269f65ffd94ad`；stderr0 bytes/SHA `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`。24组同数据/digest仅增加8帧就由接受变RecursionError，例如array depth486的adapter在pg_jsonb_text阶段失败。probe.py/before/after/command及summary保留。此前两次协调者准备错误（raw写入参数、guard参数）在执行旧入口前终止，未计入观察或通过；目录保留。

这些只是有限shape、叶值、包装栈的观察，支持“结果依赖调用上下文”，不证明任何完整接受域或统一depth cap。两批历史探针没有本澄清要求的全部profile元数据，不能直接冒充后续完成证据。

## 2. 责任规则

以下解释现行 PGNUM §1/3/5 的“能计算摘要不等于资格”和“资源不足不得伪装数据拒绝”，并新增明确的验收证据协议；不新增产品错误码、IPC字段、SQL、准入上限或第七delta。

1. **H字节计算。** A2 legacy helper是纯H投影。对每个绑定输入来源及固定实际oracle上下文的必需case，原helper完整UTF8 bytes成功返回时，Rust必须逐字节相同；hash只是完整性，不代替bytes。仅返回Python中间str不算完整H成功。原正常合同拒绝仍按原入口与顺序比较，不获豁免。
2. **资源失败。** 有限无环输入的原RecursionError单列 `resource_failure`，保存真实异常类型、实际入口/外层阶段、traceback确定的位置、`reason=null`和原始证据。MemoryError等真实资源错误也不得归为SQL输入拒绝或稳定descriptor拒绝。不得编造depth_exceeded、替换descriptor_mismatch、当预期负例PASS、skip、H兼容通过或批准依据。
3. **上下文独立。** 同输入的不同profile分别保留。Rust可计算某个原helper资源失败输入的bytes，但只能是Rust结果，不能填补该次缺失的H差分。其他profile成功是另一条证据，不能覆盖原失败。无需Rust模拟任意Python栈帧；不设统一depth cap，不改变J显式栈、PG/Python/J分域或既有入口限额。
4. **profile先冻结。** 在判定结果前冻结CPython binary/运行时与源码身份、recursionlimit、tracing/profiling配置、实际入口、harness到入口的调用链及padding位置/层数、输入构造与完整descriptor外层、entry前置状态。调用点实测帧深作为复现证据。不得提高recursionlimit、减少包装或改变instrumentation挑成功。没有强制全局P={0,1,8}；诊断profile和必需实际profile分开，不把任何padding成功自动认定产品主profile。
5. **A2 Done when。** 原全部适用必需H case成功结果全字节比较；资源分类/上下文不合并；针对负控实际检出错误结论。必需H case资源失败仍未完成/阻断，不能降为diagnostic-only。新增资源调查行不自动成为业务接受/拒绝目标；其诊断检测器可验证“正确检出并阻断”，被注入业务结果仍resource_failure/blocked，不计兼容PASS。不得按Rust结果或oracle资源分类删减任何已冻结集合。
6. **B3义务。** 沿真实旧调用点登记constructor/_freeze/match_pin/match_tool各自profile及上层链；合成fixture明确标示，不宣称任意产品栈。独立批准A/D/I和同次raw P来源绑定、H=N=P、原构造/匹配接受与正常拒绝reason/阶段全部保留。constructor失败，下游为upstream blocked；既有独立pin-only仍单独执行，不能互代。实际必需profile资源失败阻断该entry资格证明及依赖链。Rust可计算H或PG exact不能授予资格，另一个profile成功也不能覆盖。16个既有正控及后续冻结并集不缩减。不要求产品新增Python调用或在Rust同位置制造RecursionError。
7. **停步。** 必需实际profile不明/不可复现、必需case资源失败、正常拒绝reason/阶段改变、case/profile被重选、资源失败被其他来源/成功覆盖、提出统一cap/收紧J/新产品错误码时，阻断相关结论；独立修复可继续。改变旧运行域或要求任意Python栈等价属于另一个规范改变，本澄清不授权。

## 3. 必需破坏控制及阶段归属

A2落实适用的helper/证据控制；真实registry路径与资格控制由B3实施，不能提前声称A2已完成B3。

| ID | 必须检出的错误结论 |
|---|---|
| HR-N1 | 将RecursionError改为稳定reason、数据拒绝或预期负例PASS |
| HR-N2 | 同输入padded failure与unpadded success合并，或丢失profile身份 |
| HR-N3 | 原helper资源失败仅凭Rust bytes获得H差分通过或批准资格 |
| HR-N4 | 跳过_freeze/constructor，用独立helper代替真实旧入口 |
| HR-N5 | 浅entry+深pin与深entry全链互相代替 |
| HR-N6 | 删除/降级必需case，提高recursionlimit或替换profile覆盖原失败 |
| HR-N7 | 浅层descriptor_mismatch和深层resource_failure归为同拒绝 |
| HR-N8 | 按array观察阈值限制object/mixed或J |

## 4. 全部实质主张对账

相同事实合并时保留所有来源；下表包含两lane单独建议、冲突及限制，不按多数或长度裁决。

| ID/来源 | 主张和核证 | disposition |
|---|---|---|
| F1 L1当前分析；L2 C1 | 原helper/_freeze分别递归、shape栈消耗不同，J显式栈。已读canonical.py全部相关函数 | accepted |
| F2 L1当前分析/C7；L2 C2 | adapter/v1 tool/两match路径顺序不同，match_tool现场造tool；不捕获资源错误。已读registry.py:122–241、419–478 | accepted |
| F3 L1当前分析/unknown；L2 C3 | 原两探针不同集；同值异栈反例支持上下文依赖，不支持全域cap。协调者实际1436行/24对，pair2178行独立 | accepted |
| F4 L1当前分析 | from_descriptor/from_manifest在特定阶段捕获RecursionError，不能倒灌v1直构造/匹配。已读对应except；v2全部可达性未实测 | accepted |
| F5 L1 C2；L2 I1/N6.1 | 显式批准快照/五字段来源决定准入；H可算不提供资格。PGNUM§1/5和registry构造/lookup核对；原lookup现有lower行为保留 | accepted |
| I1 L1 C1/C4；L2 I1/N1 | H成功完整bytes比较，与资格分离；完整路径含UTF8 encode。已核descriptor_digest和PGNUM原条款 | accepted |
| I2 L1 C3（若意味着免除旧失败阶段） | 资源错误不属于任何旧reason/阶段合同，可忽略其失败。原事实/阶段仍须保留且必需失败阻断，不能豁免 | rejected |
| I3 L1 C3/C9；L2 I1/N2 | 资源错误独立分类、无reason显式null，不伪装正常拒绝/PASS/skip。现行资源条款支持；证据字段新明示 | accepted |
| I4 L1 C10；L2 N4/N8 | 不模拟任意Python栈，不新增统一cap，不收紧J。原合同和同值异结果实证支持；不是对所有可能固定profile模拟方案的数学禁止证明 | accepted |
| N1 L1§3.1/C5 | 强制跨全部padding聚合为STABLE/RESOURCE，并因任一padding失败否定其他profile资格 | rejected |
| N2 L1§3.2/C6 | 强制P={0,1,8}可直接复用协调者stdout SHA。该SHA实际只有0/8；没有规范依据让任意诊断包装决定实际资格 | rejected |
| N3 L2 N3/N4；L1 profile元数据部分 | 先冻结实际profile、上下文链/源码/环境/输入/前置状态，独立记录，不挑成功；生产链未测不宣称覆盖。采规则4 | accepted |
| N4 L1§3.3.1/.2 | 必需成功H全bytes比较；迭代reference可补充核对但不取代原helper。前者既有义务，后者可用辅助诊断 | accepted |
| N5 L1§3.3.3 | 对全部RESOURCE强制Rust返回bytes并等于迭代reference，作为追加硬Done when。不是既有合同；不得用迭代结果填缺失oracle | rejected |
| N6 L1§3.3.4；L2 N1 | 正常数据拒绝仍比较，不将非finite/类型等自动并入RESOURCE。R11不改其他异常合同 | accepted |
| N7 L1§3.3.5 | 强制legacy_pg_bytes改crate私有。资格不能由bytes授予成立，但可见性本身不证明资格，具体API改动未评实现，不作新硬要求 | rejected |
| N8 L2 N5；L1§3.4必需阻断部分 | 必需case资源失败未完成/阻断；不删或降级、不同profile不能覆盖；诊断观察与业务目标分开。采规则5/6 | accepted |
| N9 L1§3.5/C8 | 按oracle STABLE/RESOURCE自动决定新增case是否进入必需集/将资源带排除。可能掩盖既有和新增合同义务，未授权集合重选 | rejected |
| N10 L1 C11/§3.8 | 一律把“带内entry不主张等价”作为域豁免，或另设携oracle资格的产品cap。不得减必需集合；不新增产品政策 | rejected |
| N11 L2 N6.2–6；L1§3.4 | B3分路径/阶段/来源/原reason，资源失败upstream blocked、pin-only不互代，必需资格仍阻断。采规则6 | accepted |
| N12 L2 N7；L1§3.6重合部分 | 针对资源被改reason/PASS/skip、丢profile、拿H自批准、删case、绕constructor的负控。采HR-N1–N8；全P固定负控不采 | accepted |
| N13 L2 N8；L1§3.7重合部分 | 必需资源/上下文缺证/拒绝改变/替换profile停止相关链；不阻止独立工作。采规则7；诊断不同profile差异本身不等于全局阻断 | accepted |
| N14 L1§4；L2§4/实施顺序 | 新具名文档、manifest绑定、原pair落实适用负控合理；不代表执行已通过 | accepted |
| N15 L1§4；L2§4（修改冻结原件建议） | 回写已冻结plan/PGNUM正文指针，或为R11改旧v6 schema/corpus。违反原字节/历史身份保全；改为独立新文档及后续manifest受控演进 | rejected |
| N16 L1 unknown serde递归/disable新feature说法 | 属另一R10范围，不在本澄清新增依赖或实现裁决；正式workspace已存在，不能据树缓存判断不存在。保持A2原修复和依赖闭包要求 | rejected |
| N17 L1§3.8“无需选C”；L2总结/N8 | 本责任澄清无需改变产品接受域；若提出新cap或任意栈等价需另案。现有授权可继续实施证据规则，不授Git权限 | accepted |

## 5. 落盘与身份

本新文件由协调者登记。已哈希冻结的计划、PGNUM原裁决、v6原case/schema、P0/A1证据和旧review快照保持原字节，不回填指针。原A2 pair将本文件显式登记到A2/M1 manifest规范输入，按新source identity冻结；历史aggregate不再用于新候选。新helper/profile/分类控制可作为A2新增受控文件/证据，与冻结原corpus并行且不减少其必需执行集。

本文件不声称任何新Rust build、完整A2或B3通过；完整fresh build/replay和协调者独立验收仍待资源与修复完成。无SQL_LOAD_ORDER变更，无暂存/提交/推送。
