# B1 唯一 P prefix 资源失败 — 独立审计后的 Oracle 输入

状态：**原prefix不接受 / Q未触发 / FULL1与FULL2 LOCKED / B1 UNVERIFIED / M1 INCOMPLETE**。本文件追加实际失败和独立审计事实；不修改原记录、原计划、P源码/冻结面、reader/schema、包或任何运行证据。用户要求DP2→逐批fresh278/FULL1/FULL2与独立审计→B1 release，并授权按Oracle具名裁决修订。不是扩预算、重跑唯一P prefix或新增生产机会的授权。

## 当前身份与核验范围

worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；branch `v25/m0-baseline`；HEAD `324ca7396b7f72ce5de8555766162bed618a630f`，root本轮Git只读再次确认。source750/local closure46 aggregate `9691f40530a9241365e44e8b86c3f880577271adb9a4b30cf7b3cdc8ac167615`，frozen689/insert-only/三函数字节及原预算、guard、Q条件不改。完整finite started1/retries0/remaining0，不再运行。

DP2历史静态接受保留；新发现的FULL C01/C02映射问题另见 `v25-m1-b1-full-reader-mapping-reconciliation-2026-11-14.md`。唯一prefix operator为E3150BB0，actual原caller90147/outer90166/worker90169；生产机会已消耗，没有重启、修复运行或后续FULL。

## 原始封存交付

`prompt-exports/v25-m1-b1-dp3-prefix-runtime-20261114-01/delivery-01/DELIVERY.json`：237449 B / SHA `7531e5d2d2442af202023586b585c28060f452136aae843db389a8757c74fb89` /0600。sealed index `SEALED-MEMBERS.jsonl`：135659862 B / `12bfb2f1ed12d68ed726592ecc686ef29768b7f3f5412410d2d5f53222286704`。29684成员=26185regular+3499directories/0symlink，logical2715179309B。root实读交付hash；独立审计全量流式核每项bytes/SHA/所有已捕获stat/xattr/ancestor/exact成员集合，全部匹配。此为保全实况，不是生产通过或writer干净证明。

原operator交付 `operator-delivery-01/INDEX.json`：23161 B / `5688153501291876ca962f1da32ae7a20239403f261adc130fdd1beaebf6244f`；OPERATOR-RESULT.json：27931 B / `468ebe5a40d1d0905c098a94db37549556d4854c0fc845dd861d428afcc16514`。原schema实际exit2/REJECTED（20 checks:4PASS/16FAIL，缺55捕获）；supplemental因manifest/W8/prior-end/markers/pins缺失不能绑定，未运行success binder。旧结构reader结果不代替本次原独立失败审计。

## 原完整独立失败审计

非生产者session `918DA732-B3DC-4022-A269-135A3509E4BC` 已完成并停止。根目录 `prompt-exports/v25-m1-b1-original-prefix-independent-20261114-bf4lrecd/actual-failure-avzqf8pb/final-01/`。

- FINAL-RECEIPT.json：4584 B / `e12233a7304b1753b8ff83072669e2f154d818858cc09cbcf4e3d0ffd57c1978` /0600；audit_complete=true、production_accepted=false、status=REJECTED_INCOMPLETE_ORIGINAL_PREFIX。
- ORIGINAL-CHECKLIST-VERDICT.json：229970 B / `4dbd7506971ee584ae28a543119005f8d2f4da2803394e1bbeb8e077c3bfeda7`；原72义务=32 PROVED/14 FAIL/26 UNKNOWN，原谓词未改。
- ORACLE-INPUT.md：4559 B / `4637d43852f1f2e2f7e3e0fd27f6e4c57b898b0e4c545ab657e1a82a4bb633b4`，本文件下述内容完整保留其决定性事实。
- 全量取证DELIVERY-VERIFICATION-v2.json：9439 B / `442b402be9f3b42ef0b3ad24893f579092fd2e03fbeb9f5ad42c2f3d59a73ce3`；逐成员MEMBER-VERIFICATION-v2.jsonl：11996455 B / `36e2bd8c52dd9c462f14402dd10ed5999bef8087c1aaa53d766a33ec3158f37c`。
- root实核FINAL-RECEIPT全部10项直接pins的size/SHA/mode全部匹配；root没有重做独立者全量29684原文件审计。root另直接核guardian/outer-result.json（145997 B / bc57549d43a945a5cc4bb1e88a38486f5a239dc93d37881f39ad80fe6013e291）及owner/command-result.json（77024 B / 4222ca8516f8692981063586e3c65c4df1f2b8b674d08639f3492dd72291a4ed）的失败/清理/源码字段。

## 实际终态、资源及已证域

caller actual1；outer process actual2；worker actual-15，outer-result.exit记录worker而非outer自身；classified2单列。outer.error={category:resource,error_class:Unverified,operation:guardian.tick,reason:b1_guardian_rss_resource}，不是null。launcher reason=b1_guardian_batch_unverified；worker result、UNVERIFIED和专用b1_a2_memory_prefix_stop业务reason缺失，业务reason UNKNOWN。原ROOT-OWNED-VALIDATION.py:158 postflight AssertionError，无owner completion。

全4847 Guardian样本000000..004846，只有末样本超过owned限额：parent-inclusive owned2407383040 B >2147483648，worker2366685184 B；超限非仅parent计入所致。observed_owned不含parent，10911744残量不是随意分摊证据。最大样本间隔1.221932333s，0.5s只是调度目标；原监控域无loss。资源终止后无原连续heartbeat，不造后来监控。全266命令971 inner样本峰456146944 B，free最低13117714432 B，scratch最高2773151744 B；原wall/output/空间/资源预算不改。root不归因到某个对象、allocator或循环。

266 finals/intents exact expected[:266]、前23 compile及345compile pins、每条intent/final/raw/admission/ACK/nested owner/dependency monotone joins全部通过。12后续命令未尝试。原17 observations只有2个，最后catalog-released-prior-before，commands266，随后prior-begin留存。first prepare请求/案例全bytes匹配、原verify receipt存在，a2-regression-inputs.json已经落盘；不能推断第二prepare/比较或其他后续成功。

268 registered identities exact；原native states false/errors[]，Guardian direct worker allgone/reaped/clean；266nested tokens和原terminal逐项重读一致。未运行新ps/probe/GONE/signal。原成功路径未存全部native syscall历史，NOT_CAPTURED；无sidecar不是单独clean证据。这些不修复owner postflight或PG责任。

## 关键UNKNOWN与Q门

原§4.4/§8要求：唯一P prefix独立失败审计正面证实仅资源失败、source/monitor/evidence/nativecleanup干净、未到A4/PG/formal；不能在poison状态无法恢复且无正面证据排除验证/身份失败时触发Q。

本次P私有目录缺失，但 `_b1_binding` / `_b1_spill` 的exact-type audit / `scan_secrets(expected)` 位于mkdir之前。SIGTERM/-15可能早于BaseException handler；无stack/heap/exception/poison状态，无法排除验证、扫描、身份失败被中断。独立结论是 **writer中断一致性/evidence干净及仅资源失败 UNKNOWN**，不是resource-only正面证书。封存bytes/identity一致不等于writer/evidence干净。Captured source750/current9691、compile/module before-after、Python/external/base匹配；原终态三处AFTER未证。

无A4/PG/formal/consume命名工件、0fixture-runtime request、outer.fixture_runtime显式null及原顺序支持未到这些阶段；worker fixture_launch_attempted/pg_completed缺字段仍UNKNOWN。PG_owner原值仍 `NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`，没有RETURNED_UNUSED。未取得PG不等于责任交还；不得补写completion或用后来GONE修旧状态。

包装偏差：reader-operator-01及seal-operator-01的四个stdout/stderr为0644、父0700；stderr空，stdout仅状态/计数/路径/hash。0600政策FAIL不豁免；未发现披露证据，ACL/访问史NOT_CAPTURED。原index builder在postterminal actual1/b1_phase_private_mode，后续INDEX仅记录实况，原件未chmod。偏差与原RSS原因分列，mode本身也不证明业务篡改。

独立审计自身适配/构造错误全部保留：零symlink计数字典、Darwin无os.listxattr、guard/build profile错误字段绑定、报告构造语法错误、前序四工具0644造成发布检查actual1；最终使用新final-01（0700/0600/O_EXCL）发布失败审计，原工具/metadata不改。最终审计complete不等于production或包装通过；不回填任何原运行缺口。

## 另一个静态阻断：重复consume

见 `v25-m1-b1-repeated-consume-static-evidence-2026-11-14.md`。作者按停止条件停止、未生成新reader/schema。独立静态展开原正常成功路径为6轮A2→A3→A4，18consume/36尾observations；最后full-key A4:consume-after；原配方无各一次。C01callee闭合真实A4零追加、integer4/H42两条，A4seal278/late284。此前Oracle/root M13的六tail前提不成立，不能去重观察或减少proof_validator来迎合reader。

root实核新静态REPORT.md6514 B/38db1ca01bb8d5762ad41f08dcbab75aef3c2b875e456c88cb2ca68a4140c305；SCHEDULE.json30214 B/857fe034ace3a0e32bebe7455abbc9d70f8c11bb35de2b1ad17384b6da32aea5；C01-CALLEE-EFFECTS.json6690 B/d87c7a42e395ee74d8191eb25c3e693cf9069bf95f9f635698d37e68914d5d3f，均0600。

## 请Oracle具名裁决

1. 原合同下Q能否触发？哪些缺口是原writer/PG事实UNKNOWN、哪些只是失败后包装/审计工具偏差，不能混成同一原因。不得将UNKNOWN写成clean或把classified2当actual退出。
2. 若不能触发，现存sealed证据还有哪些真正可行的只读闭合动作？不能重建producer/evaluator/seal/consume、补写completion、运行新cleanup probe、重跑finite/P prefix、加预算/新机会、绕过原接受。若证据已不可恢复，应明确STOP，而非不断新造门槛或猜测因果。
3. 对PG责任，是否能在不改原record/不冒称原RETURNED_UNUSED前提下，从现有原ledger给出有限独立责任说明；这是否仍不足以修复prefix/Q？只提原合同允许的具体动作。
4. 对C02新6轮/18次/36条schedule作有界续裁决，撤回上一轮六tail/各一次错误前提，保留每次原consume及完整原proof_validator义务。若P链已停止，FULL映射静态修订是否仍应完成，或应明确DEFERRED；不把静态修订当恢复P/Q机会。
5. 给当前可执行的最短后续及准确收尾状态。若必须改变原Q触发条件/接受/预算/候选机会才能继续，明确那是原范围外的具名修约及具体后果，不自动实施或声称既有泛化授权已消除硬门。

本轮没有Git写，原4tracked修改保持；B1 release合取条件尚不成立，不能通过只更新工件宣布完成。
