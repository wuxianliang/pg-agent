# B1 external amendment — Oracle reconciliation

2026-11-13。用户当前委托：**“用 Oracle 判断如何继续推进之前的计划”**。原执行任务仍为按closeout计划推进B1；本次是新external冲突的有界技术裁决，不重开旧plan/design或P code review。

**Oracle reconciliation：2/2 lanes completed，无失败lane。** Group `5F717B5A-905F-40DF-B050-ADDFA70FE05D`，L1 chat `new-chat-9B9FE6`，L2 chat `new-chat-oracle-2-0D0DF9`。已读全组至 End of Oracle group。导出 `prompt-exports/oracle-plan-2026-11-13-202829-new-chat-9b9fe6-4723.md`，37654 B / SHA `2aa01cf3a966f868e93fb20edb654cfc1ecd1c7170caa54ef8ccd1b6b136e534`。

## 全部实质意见inventory及裁决

每行disposition仅一个；accepted的范围以下列核验与限制为准。源码证据为原 `v25/harness/m1_b1_identity.py`，重点 `_binding_rows`、`_binding_observe`、`_bound_external_identity`、`B1Inputs.capture/check`。私有证据见I2 blocked与proposal交付；协调者在本轮再次核原/新声明SHA，递归核全部4342变更，核全部750当前source rows。

| ID | 来源 | 实质意见 | 核验与采用范围 | disposition |
|---|---|---|---|---|
| O01 | L1,L2 | 接受精确draft为新的固定external声明 | 路径保持proposal目录原文件，4670303 B / f64ee7de44a897de7f90c727196706dc56d2d8c107d580e00bbcf7570df86a42，mode0600；仅此身份，无自动更新权 | accepted |
| O02 | L1,L2 | sibling保留previous16777226符合原schema，third-epoch为固定format | 原代码previous来自catalog transition，而非上一declaration；六键schema、format和transition精确检查保持 | accepted |
| O03 | L1,L2 | device-only重绑不改冻结oracle，但改变批准输入和派生资格 | `_binding_rows`机械拒绝非device变化；必须新下游身份/候选，不继承历史runtime资格 | accepted |
| O04 | L1,L2 | 4342 leaves、4341有序域occurrences、3175 unique paths口径不同 | proposal独立验证及本轮root递归diff；不对重叠域去重以缩减覆盖 | accepted |
| O05 | L1,L2 | 1095非readset package文件不新增SHA实测义务 | 原代码只对原readset读bytes；保留metadata/size范围，不冒称全字节证明 | accepted |
| O06 | L1,L2 | 证据足以选择输入，draft exit0不授DP2/生产资格 | 原声明exit1与draft-only exit0及封闭diff均已留档；正式组合重验尚待执行 | accepted |
| O07 | L1,L2 | root可据本次用户委托记录amendment，不再问同一选项 | 用户明确交Oracle判断；root承担决定，记录原话/技术建议/自身决定，prior_user_approval_of_sha=false；不冒充用户逐字批准SHA | accepted |
| O08 | L1,L2 | 独立receipt/addendum，不改protected旧计划/旧receipt/proposal | 旧9文档及proposal状态为历史，原样保留；新文件具名修订旧固定pin | accepted |
| O09 | L1,L2 | draft保持原path/bytes含DRAFT文件名，不移动复制为另一operative path | 原binding将绝对路径与bytes纳入输入身份，正式使用原路径 | accepted |
| O10 | L1,L2 | 正式external + 完整B1Inputs.capture/check实际成功后才继续 | 原capture包含source/python/full_entry/external，check重算同binding；明确记录actual argv/exit与before/after，不转用draft-only结果 | accepted |
| O11 | L1,L2 | 全过程串行、重验source750/closure/689/insert-only/三函数 | 本轮750 rows仍为b8ecb28418e3fc19db4527e1a050c1c1eaf936c48d8b39bde119c1fe075a8295；正式批需重新展开集合与原接口重验，无并行writer | accepted |
| O12 | L1,L2 | 复用已接受controls而不重开review | 仅按每项实际源码/外部依赖和pins判适用；不因aggregate相同就宣布所有旧control自动具备新external资格，不rebased旧结果 | accepted |
| O13 | L1,L2 | 新external下重跑廉价named-function R4 | 保留check ID/check_count1/whole函数与inverse/负控；新O_EXCL输入与receipt，不改旧false字段，不跑完整昂贵R4 | accepted |
| O14 | L1,L2 | 逐项实例化source-finalization和受影响spec/owner/manifest/caller | old→new依赖表，不全局替SHA，不删除hard-stop；protected addendum依赖须无环 | accepted |
| O15 | L1,L2 | source manifest不应为新私有工件手工改集合 | 原b1_source_identity实际展开为准；若变化须处理真实差异，不以排除路径维持750 | accepted |
| O16 | L1,L2 | success schema/readers须从原producer定义映射、launch前冻谓词 | 原prefix/FULL配方及closeout§7为权威；合成fixture仅验证reader，不是实跑PASS；不可把failure-only reader改名 | accepted |
| O17 | L1,L2 | reader负控覆盖missing、计数/集合、terminal/join、consume、PG、source/external、supplemental | 缺字段不默认false、UNKNOWN不接受、审计不补seal/consume/marker；交付后只绑定actual schema/path/capture，不随输出放宽谓词 | accepted |
| O18 | L1,L2 | per-lane reserve整数账，metadata必须有保守上界 | payload/blockround/固定数量与字段/实际metadata相互支持；同inode partial/final取生命周期最大值，已物化不重扣，无额外6GiB扣项 | accepted |
| O19 | L1 | 当前最终module补一次full-spill，约68s | 作为新I2有限容量证据：final helper已改、完整metadata reserve尚UNKNOWN，故一次fresh离线测量有实际目的；不是第三次生产prepare，不赋资源资格，不新增反复producer测试 | accepted |
| O20 | L2 | 旧full-spill可凭成功路径适用性保留 | 保留其历史源身份和deterministic payload依据，不能标为新module实跑；若O19执行，新结果另记，两者不互相覆盖 | accepted |
| O21 | L1 | 用statvfs差值配合字段/数量上界计算metadata | statvfs变化会受同FS其他活动影响，只作支持测量；采用显式字段/数量/分配依据的保守账，单次delta不构成上界，缺依据仍UNKNOWN | accepted |
| O22 | L1 | SHA唯一确定payload长度 | SHA自身不是长度证明；长度须由原producer确定性、canonical规则、实际count/bytes/hash共同支持；现有158695957测量保留，正式新测量另核 | rejected |
| O23 | L1,L2 | 三fresh无环lane包，完整静态交付后解锁prefix | 原spec→owner→helper/preflight→manifests→package→caller→launch→delivery顺序；caller不自pin，完整vector与binding triple显式，runtime槽NOT_STARTED不当PASS | accepted |
| O24 | L1 | 旧SHA在任何位置都不应出现 | 只要求operative external参数及派生active绑定引用新SHA；历史来源/old→new对照必须保留旧SHA，禁止全域扫描零旧SHA的过宽标准 | rejected |
| O25 | L1,L2 | 独立复核I2实际bytes/exits后root写DP2接受 | 不以partial package或draft通过解锁I3，独立读者检查控制/closure/reader/reserve/拓扑 | accepted |
| O26 | L1,L2 | 唯一runtime链及Q门不变 | prefix audit→FULL1 audit→FULL2 audit→B1release；各lane实际准入，FULL失败停止不重试/Q，Q仅P prefix干净resource失败的独立证据触发 | accepted |
| O27 | L1,L2 | device/非device再漂移停止，不自动追随新环境 | 原validator负责fail-closed；本次仅批准精确f64ee7de…，其他声明/validator/anchor改动需新具名决策，不作成因归因 | accepted |
| O28 | L1,L2 | FULL1/FULL2共同source/规范/Python/external身份相同，资源身份分别记录 | 不能跨external SHA拼两批；lane路径/PGID/birth/binary等实际metadata不能归一化 | accepted |
| O29 | L1,L2 | 保留资源/清理/PG/acceptance false及M1未完成状态 | 原start/run/scratch/abort/owned预算与PG责任不变，B1release不等于M1完成，无provider真实调用或Git预授权扩张 | accepted |
| O30 | L1 | 旧声明下从未取得任何external资格、原validator一直exit1 | 现有证据只证明当前环境下原声明失败，不能推出所有历史都失败；不回写历史资格，也不影响新资格必须重建的结论 | rejected |
| O31 | L1,L2 | 失败即停，不降低条件后重试 | 原guard/身份/生产失败不得绕过；不扩大解释为禁止计划允许的有限脚本修复或负控预期失败，所有attempt仍保留 | accepted |
| O32 | L1,L2 | 不新增Oracle/review研究轮、不再修改P代码 | 本次user明确授权的新冲突裁决到此结束；后续用实际artifact核验及计划独立audit，不递归加审查 | accepted |

无未决实质分歧。两lane路径命名建议不同属普通实施选择，统一新批 `prompt-exports/v25-m1-b1-i2-resume-20261113-01/`，不复用旧目录。L1把完整B1Inputs组合放在正式检查中，L2先external再组合，采用后者明确记录两个步骤、最后同binding check。

## root决定与执行门

root采纳O01，按本次用户委托自行承担具名决定，只批准上述精确path/size/SHA，另写amendment receipt。本裁决不声称用户此前逐字批准SHA。旧protected文档、旧external声明、旧blocked记录和proposal全部只读。

续推分三项：A 新binding正式重验/组合capture+check/source稳定/新R4；B 完整success readers、一次有目的full-spill与reserve、新无环fresh三lane包及独立复核；C DP2正式接受后才逐lane运行及独立审计。每项以实际闭合交付解锁下一项。当前仅解除“应选择哪份声明”的决策阻断，DP2未接受，I3仍LOCKED，B1 UNVERIFIED/M1 INCOMPLETE。
