# B1 FULL repeated-consume — 新增静态证据

状态：STATIC EVIDENCE / 尚未Oracle裁决或修订接受。此文件追加纠正上一轮Oracle/root关于六条tail/consume各一次的前提；不改旧文档、reader/schema、源码或原配方。

## 发现与独立展开

作者 `4EA570FE-067A-4368-8E79-735598932F58` 在轻量静态阶段A发现原proof_validator/check_overlay会重复consume，按停止条件停止，未生成新reader/schema、运行controls或物化包。报告：`prompt-exports/v25-m1-b1-full-mapping-stage-a-stop-20261114-9a49c357/REPORT.md`。

另一独立读者 `035F4C27-4B6F-49A5-B999-984FCFD9BEBD` 按实际冻结source750、pinned matrix/overlay的原顺序展开正常成功路径，交付 `prompt-exports/v25-m1-b1-consume-static-schedule-20261114-sixf5766/{REPORT.md,SCHEDULE.json,C01-CALLEE-EFFECTS.json}`。仅只读JSON/AST和轻量静态计算，没有执行原producer/evaluator/proof_validator/seal/consume，也未读当前run输出。相关25源成员与750记录匹配；未重展开750，静态xattrs NOT_CAPTURED。以下是静态推导，不是actual成功证明。

## 精确正常路径

从suite:431的a4-after开始，后续共有6轮(A2→A3→A4)，18次consume、36条consume-before/after；完整full keys是B1.REGRESSION.A2/A3/A4。每次两端commands均为284，最后boundary为 `B1.REGRESSION.A4:consume-after`。

| 轮 | 原调用来源 | consume序号 |
|---|---|---|
| 1 | build_resolutions:207–208构造原regression proofs | 1–3 |
| 2 | require_full_obligations registry零基6528项B1.ASSERT.NATIVE.ORDER_INVARIANCE → verify_assertion → receipt.proofs | 4–6 |
| 3 | check_overlay / matrix obligation603 / B1.ORDER.DUPLICATE_FIRST_POSITION_LAST_VALUE | 7–9 |
| 4 | obligation604 / B1.ORDER.DUPLICATE_VALID_OVERWRITES_INVALID | 10–12 |
| 5 | obligation605 / B1.ORDER.NO_DUPLICATE_REVERSED | 13–15 |
| 6 | obligation606 / B1.ORDER.CODEC_INVARIANCE | 16–18 |

每轮都依次A2 before/after、A3 before/after、A4 before/after；a4-after之后完整tail为这36条，含a4-after自身为37条。原成功路径全局共61条observations：suite4个显式观察+A2/A3/A4各7个evaluate观察+36 consume；a4-after序号00024、最后00060。异常可能提前停止；不以静态表断言任何actual已完成。

registry6679项中只有一个RUST_NATIVE_AND_FULL_REGRESSIONS，keys与13个PROOF_IDS交集为空。suite内存proofs按(ORDER,A2,A3,A4)插入，verify_assertion按内存顺序迭代；磁盘canonical排序不能改变这份live字典。ORDER仅回入native分支，无consume。check_overlay的blocked顺序来自matrix.obligations，不是set或proposal假定顺序；六项为RESOURCE004(597)、RESOURCE009(602)、四ORDER(603..606)。前两项无regression proofs，四ORDER required_proof_ids顺序均REBASE/ORDER/A2/A3/A4；仅最后三者consume。其他DIRECT/H42/DOUBLE/mutant/pgnum递归已闭合，没有额外consume/command。

实际matrix为9637871 B / SHA256 `12d1d628b59e24a71b2a704dffacec1b6ae738e7ac6b72affb3d3fdbe63bdac5`。完整输入路径/pins及逐条调用链见私有静态包。root直接实读contracts:184–234、resolutions:222–277，确认require_full_obligations会遍历registry并调用check_overlay，check_overlay逐required_proof调用proof_validator，verify_resolution的regression分支会再次regression_facts。精确6轮来自独立数据/调用图展开，root未自行重算完整schedule。

## C01补齐证据

独立callee核验：run_a4_sealed→execute_a4→run_a4→closure/source controls/run_pg→live return/evaluator/capture/readset/seal对真实candidate.commands零追加。A4Build拒绝closure中的freeze/verify/verify_a2/seal，copy-source为source/recipe深拷贝；run_pg helper/driver走原admitted subprocess/DuplexDriver。RecordedReplay虽存builder，类/mixin不据此发command；detector收到commands独立副本；继承assert_stable/command_environment/source/copy链不追加。integer-env继承循环按None/0/640/5000正常返回各追加1条；单次H42 replay_chunk追加rust/original两条。由此原A4 seal278、late最终284静态闭合，非仅凭copy一行推论；绝不声称A4没有子进程或IO。

## 原权威与待裁决

原FULL-INDEPENDENT-AUDIT.json仍为7400 B / SHA `a8e53dd875a008e0136762f3e4489c3d59d83c192399ff1a8962f2de828a09c6`，没有consume各一次要求；原义为真实consume/原resolution时序/完整proof_validator和late284。旧私有reader len(before)==len(after)==1，以及前轮Oracle/root M13的六tail均不是源码合法成功序列。不得删、去重或过滤生产observations，也不得减少proof_validator来迎合reader。

下一Oracle需具名裁决：C02应如何以源/固定输入派生的18次完整schedule绑定，如何保持每次相邻配对、时序/commands/资源样本等原检查；是否为私有映射纠正而非原义务放宽。实现、controls、费用、FULL包和独立接受均尚未完成；不能凭本静态推导启动FULL或发布B1。当前P prefix另已实际资源失败，仍待独立失败审计/Q事实，不能把FULL修映射当作恢复生产机会。
