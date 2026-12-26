# B1 DP2 独立接受 — 2026-11-14

状态：**DP2 ACCEPTED / 当前9691静态闭合完成**。仅解锁下一阶段fresh278的独立准入与单独派发；本记录不是lane launch、生产PASS或B1 release。FULL1/FULL2仍待前批独立审计，B1 UNVERIFIED / M1 INCOMPLETE / Q=false。

## 已接受交付

- worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`；source750 / local closure46，aggregate `9691f40530a9241365e44e8b86c3f880577271adb9a4b30cf7b3cdc8ac167615`。生产源码、冻结面、原预算/guard/Q/完整接受要求未改。
- private入口 `prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/FINAL-DELIVERY-v5.json`，6232 B / SHA `878fe7f95e29da49088c93e5ff836b71e31608fbea4dd8cf508fadc52ad2d6a8`。
- 当前仅使用 `lanes-v05/{prefix,full1,full2}`；最终seal28392 B / `670a462753316442643a7423d84981f71cecceb30e1b889046451abd07d05cc6`。旧lane/reader/reserve/失败均保留，不执行旧模板。
- root流式独立核交付索引20730文件、855目录，208546268 B，size/SHA/mode全部匹配；receipt `ROOT-DP2-INPUT-AUDIT-v5.json`。最终包78项pins亦实读全匹配。
- 独立reader审计 `prompt-exports/v25-m1-b1-reader-independent-20261114-ub4vtkp0/`：原B01–B04分别由原review、v4 delta和最终 `DELTA-v5-FINAL-RECEIPT.json` 对账，最终无剩余reader阻断。接受真实phase文件名/full prior_seals keys、原approved dependency snapshot/monotone transition、当前source authority与原字段含义。原12份metadata整文件1MiB cap、W1R七marker、当前W2/W3与资格复用域已核。
- 独立reserve/包审计 `prompt-exports/v25-m1-b1-reserve-independent-20261114-bd2naslu/FINAL-v5-CLOSURE.json`：1793引用匹配、DAG无环、三lane向量/实际静态argv与closure/准入锁一致、路径与reserve域相符；未发现剩余闭包阻断。原review/v4 delta保留。
- actual controls保留完整argv/cwd/清洗env/intent/exit：25schema cases的3个synthetic positive exit3与22negative exit2，仅schema证明；原dependency合法growth接受/错误equal拒绝；最后full-key positive3、short-only/alias negative2。有限/static driver退出0不冒充生产PASS。

## 容量方法与限制

采用具名Oracle方法修订，见本日 reserve-method-amendment / xattr-accounting reconciliation。原R34/旧UNKNOWN保持；没有追认为旧充分界成立。payload经验费168787968 B；metadata按原cap成功域→有限转换→逐项uncapped future-xattr经验模板，C=max(B_accounting,A,D)，全部P新增postrun输出列账。无baseline6GiB/PG/A2/A3/W8或已物化重复收费，无FULL-before-launch循环。prefix/FULL1/FULL2经验R分别182984704/183222272/183144448 B。

这些费用不是未来充分容量保证，合法输出也可能低估，可能ENOSPC、证据UNKNOWN或耗费lane机会；原guard不能恢复该保证。每lane仍须实际fresh preflight/freeze/upstream/root release、tail SHA与F_launch−R>=13958643712；runtime身份按原阶段绑定。未来可得更高allocation观察只向后单调更新费用/显式新版pin，不改变接受谓词或补造样本。

## Root 接受与后续

机器接受收据：`prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/ROOT-DP2-ACCEPTANCE-v5.json`，7037 B / SHA256 `2d8d1684561ae57804cff609ee6bfc2a41871eafc3030238ed09e410d252747a`，明确DP2=true、launch_authorized_by_this_receipt=false、FULL1/FULL2=false。

root首次收据构造把审计的empty-list误当integer0，actual exit1且未发布接受；原因与修正记录 `ROOT-ACCEPTANCE-CONSTRUCTION-FAILURE-01.json`，随后仅修收据类型判断退出0，无业务重跑或谓词放宽。

下一派发仅fresh278及其独立审计。它的合法成功为原诊断合同/三层actual exit2，不是FULL成功。前批实际接受后再分别解锁FULL1、FULL2；仅原prefix干净资源失败才可能触发Q。finite完整机会remaining0，不再运行。全部生产资源/cleanup/source/PG与原完整审计义务保持；无Git写，本工作包非新增Git milestone。
