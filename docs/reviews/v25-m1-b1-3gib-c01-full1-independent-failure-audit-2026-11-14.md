# C01 FULL1 独立失败审计 — 2026-11-14

**Verdict：REJECTED / FAILED_INCOMPLETE_FULL1。** 原73项逐项覆盖为17 PROVEN、9 FAIL、47 UNKNOWN；PROVEN只表示具名已发生事实成立，不表示FULL1通过。原§7.2/当前收尾计划§3要求完整链与三层actual0，现有失败与缺证不能满足。FULL1在唯一execution-01的HANDOFF已耗机会；依计划§1、§3停止，不执行FULL2/Q/重试。本收据不授权恢复或新机会，root另行处置。

审计授权为ROOT-FULL1-FAILURE-AUDIT-DISPATCH.json，2393B / 29a38e8f6a07425625569acee85b2bc4180e32e96da9d69eb20f148bad2402af。生产者失败封存：FULL1-PRODUCER-SEAL.json，3825B / 858f8f409cf864c6308ad5343165743ad93b208c2cd93fd1f85f9dc6f0106502；FULL1-ACTUAL-DELIVERY.json，10608B / 720b0869fd4fba631f70237f10cdc492a48eb1a6dfd1cdd3f00fb07ae0bff9d2。均位于本campaign的operator-full1-recovery-01（dispatch在campaign根）。

独立完整库存核验先前native命令91557已实际exit0，持久输出见下方；本次恢复未再poll该handle、未重跑全量hash。核19229成员（16209 regular、3020目录）、1182355769 regular bytes、19139唯一成员inode、19244共享路径行及15外部祖先；逐regular完整SHA、stat/xattr、目录精确children、第二遍元数据/成员稳定性均已核。此结论是失败delivery的完整性，不是业务接受。四个原缺失terminal仍缺，不从producer索引推定业务通过。

- 实际入口：root四input→caller/foreground owner34304→Guardian34390→worker34393；preflight-01 actual0、FROZEN及same-PID HANDOFF、worker原admit前缀/实际argv/token/request/ACK/hardlink已关联。原启动身份含PPID及birth。既有源码资格/静态/PREFIX接受复用，不重审；source750/closure46 aggregate 755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd。
- 终态角色：outer-result.json的exit=-15是**worker actual exit**，classified_exit=2是Guardian分类；Guardian实际进程exit、foreground实际exit均UNKNOWN。原error为category=prerequisite、operation=guardian.parent_identity、error_class=ContractError、reason=b1_resource_monitor_failed。
- 原源码m1_b1_outer.py:648–652在查询完整owner身份时异常转MonitorFailure，身份域包含PPID；原件未保存底层errno。本证不能判定owner死亡，更不能证明会话取消导致其死亡。原Guardian cleanup记录对worker PGID34393发送SIGTERM，随后worker actual -15；该已记录信号不证明owner的信号来源。载体时序沿root具名事实报告引用，不深查重做。
- 原Guardian cleanup：abort=true、all_registered_gone=true、errors=[]；worker leader reaped/GONE，nested expected89/failed=false。此为Guardian域原证，**不替代foreground owner原cleanup/wait/reaped**。恢复92历史targets的保存检查均ESRCH、保存ps无对应PID/PGID成员，且未发信号；只是较晚只读观察，不补原terminal。
- 88完整命令与原284预定顺序的前88项逐项相同，预期负控exit也精确一致。最后完整b1-p4300-017-rust actual0；另b1-p4300-017-original nested owner actual0但无完整command行。89个nested binding精确闭合，90 request/ACK包含worker；88与89不是硬作矛盾，也不补造第89完整行。原23 compile/order、345路径证明、jobs1及125缓存包/7997源文件与已核库存关联成立。
- 1615原心跳及资源字段已核。owned observed peak1869725696B、inner peak475283456B，均低于3221225472B；scratch peak1219584000B、free最低18852659200B。owned原计费另含live parent，不能只用observed_owned列表求和。**没有RSS阈值触发的原证**；monitor loss本身违反原no-monitor-loss/完整资源覆盖要求，峰值不能替代覆盖。RESOURCE004仍为原诊断、非business acceptance。
- PG：全部1615心跳fixture字段null、preflight NONE，只能证明未观测到本lane acquisition。PG终态与RETURNED/RETURNED_UNUSED均UNKNOWN，不能从null或缺字段补成功。
- 完整278/284集合未完成；只有0000 cases-before（commands23）一条phase observation，原61 observations/18 consumes完整schedule失败。A2/A3完整比较/locks、两278 seals、A4/PG/formal、607 obligations/6634 requests/6679业务assertions及6692物理receipts、H42/PGNUM/三gap、全量source/Python/external AFTER与跨run证明均按73表保留UNKNOWN或具体完整集合FAIL，不从静态配置补actual。

9个FAIL为original.formal.01、original.phase-sequence.03、original.resources.01、original.resources.03、count.commands、count.prior_commands、semantic.commands284、semantic.18consume-61obs、semantic.resources-all。它们包含同一原失败在不同具名义务中的落点，不宣称9个独立cause。其余逐项原谓词、权威位置、理由及证据pins见73表。

缺原run-01/owner/{completion.json,command-result.json,registered-process-terminal.json}及guardian/batch/result.json，亦无正常L/AUDIT-DISPATCH.json。冻结FULL-POSTRUN-AUDIT-final.py:15要求正常dispatch SHA，:19要求root_independent_postrun_audit_authorized，:22按i12_execution_directory调用audit_execution；失败审计dispatch是另一个授权schema，不能替代这些字段。正常schema/supplemental/I12 postrun命令记为NOT_INVOKED_ORIGINAL_PREREQUISITES_ABSENT，未捏造拒绝exit、未修reader/映射取得绿灯。原73由失败审计直接读原证判定，不把常规组件未运行写作PASS。

已证边界是失败delivery成员完整性、启动链、实际89 nested/88完整命令/23 compile及观测窗口/Guardian cleanup/恢复检查；未证边界是被截断的完整业务、最终身份稳定性、owner/Guardian实际exit与owner cleanup、PG归还及FULL2比较。preflight与worker BEFORE相等、compile source before/after相等及Guardian/admission单文件SHA before/after相等，只证明各自域，不等于完整最终AFTER。源码aggregate与单文件SHA分列。原R185081856/F_launch20046721024的准入已核，不据窗口值授未来空间保证。

本回合仅新建审计工件；未运行producer/evaluator/consume/PG/provider、正常postrun、FULL2、Oracle、Git或归档，无源码/冻结工具/原证修订，无新信号。先前独立采集脚本对actual_argv/guard前缀及清单可选predicate字段的假设已按原schema纠正，失败尝试保留；不属于生产包修复。

关键独立工件（相对仓库根，均0600；私有目录0700）：

- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/independent-audit-517b914b-full1-failure-11/SEALED-INVENTORY-INDEPENDENT-VERIFICATION.json`：2460B / 9228a35230fa4283c13ec697b24d2c6d90b5b90e028ce1be0a2cfd9235b5f89c。
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/independent-audit-517b914b-full1-failure-11/FAILED-FULL1-INDEPENDENT-FACTS.json`：177416B / d56fecb93cf92cc6c8881eac3282052431ae2526f53595e7e65f4ba91f8e0806。
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/independent-audit-517b914b-full1-failure-11/FAILED-FULL1-STARTUP-OFFLINE-JOINS.json`：2675B / 3267b19290f52a141a816dea6a996eb9b97ce278afe18a8e5245ab44fe4cb544。
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/independent-audit-517b914b-full1-failure-11/FULL1-ORIGINAL73-FAILURE-STATUS.json`：81305B / 863a0849ccad1b999815ae311f79736f5ad88befc3b109f9ce654db0d58ca59f。
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/independent-audit-517b914b-full1-failure-11/FULL1-ORIGINAL73-FAILURE-STATUS.md`：14231B / 751f62f49d663f983d491eb45143c29c721a622537fb2d926b25c377676c41c1。

引用载体事实：`docs/reviews/v25-m1-b1-c01-full1-execution-carrier-facts-2026-11-14.md`：9297B / b5324b4414bb025bef0804c334c158b7f329e5e5cf35919bbe8c823f7d3b55e0。
