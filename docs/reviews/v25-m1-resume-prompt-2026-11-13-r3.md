# v25 M1 收尾：新 session 交接提示词（r3）

请作为 orchestrator 继续完成 **v25 M1 全部收尾**，不要只停在 B1。用户已授权委派实施、有限控制和验收；本次交接后的新 session 可继续执行，不需要重新询问常规许可。遇到反复出现的新问题使用 Oracle 做整体诊断；已经完成的本轮 Oracle → design critique → 修订不要重跑。不要将 planning-only 历史措辞当作当前暂停令。

## 1. 唯一执行位置

- 物理根：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
- 分支：`v25/m0-baseline`；HEAD：`324ca7396b7f72ce5de8555766162bed618a630f`；无 upstream。
- binding：`wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`。
- 先读 AGENTS.md、核物理绑定/HEAD/index。不要自动切 main，不要重置/清理并行改动。原有 4 个 tracked docs modified 保留。用户要求在里程碑全部测试及工件完成后逐路径 commit/push；Git 路由仍不唯一时仅在第一次 Git 写前确认一次，不要提前阻塞技术工作。

## 2. 先读这些现成工件

1. 总收尾合同：`docs/plans/v25-m1-completion-recovery-2026-11-12.md`。
2. **当前实施计划**：`docs/plans/v25-m1-b1-joint-repair-r3-2026-11-13.md`，32226 B / SHA `8bffc6d48e7b8b053060ad811a7f2e423702adc62d483bb509a8fe6e994053d2`。§9 是 root 已采纳 design 批评后的权威修订，不要实施旧 §3 的简写而忽略 §9。
3. 本轮两路 Oracle：`prompt-exports/oracle-plan-2026-11-13-150357-new-chat-83319f-3014.md`，66719 B / SHA `cf3e8cc3489d60587e59dc2ed41da0381295bebb8882b71c3c92be4679958c02`。815 逻辑行、两路 completed；L2 有截断副本及完整重启答复。r3 已做 material-claim 对账。
4. 新 design critique：`docs/reviews/v25-m1-b1-joint-repair-r3-design-critique-2026-11-13.md`，80 行 / SHA `20f3956ba9f4225829fbbfa82d48dd7158d3a73610167d3ef3e4cc5dca57a6f7`。2 Blocker、5 Major 已在 r3 §9 逐项采纳；结论为修订后可实施，无需新一轮一般设计审查。
5. 停工 checkpoint：`prompt-exports/v25-m1-b1-r3-p-implementation-20261113-01/CHECKPOINT.json`，SHA `56091495f68cfc6029e90749b15d3b57c8ec2287022b78e5b16c5d4a833edcac`。
6. 清理补充：同目录 `CLEANUP-CHECKPOINT.json`，SHA `bdc880aa1d44fd48f131230cc760e12e000eeefa576e41639b083260a425ae2e`；以及 **`ROOT-NATIVE-CLEANUP.json`**。
7. 历史诊断入口：`docs/reviews/v25-m1-all284-diagnostic-result-2026-11-13.md`、`docs/plans/v25-m1-b1-prefix03-memory-followup-2026-11-13.md`；旧 r2 只提供历史和既有控制，不覆盖 r3。

prompt-exports 被忽略；用本物理根的精确绝对路径读取，不要因 search=0 推断不存在。大文件用定点/流式读取，避免 broad grep 整个 prompt-exports。

## 3. 交接时真实状态

**P_UNIMPLEMENTED / B1 UNVERIFIED / M1 INCOMPLETE。本 session 没有修改产品源码或测试，没有运行新 controls、278 prefix、FULL、PG 或 provider。**

- `v25/harness/m1_b1_regression.py` 仍为 7023 B / SHA `9b1adfcc3654343f8e93efe9bb32a0612cab7e53e06b856a1996d280668ad856`。
- `v25/tests/test_b1_prior_lifetime_controls.py` **不存在**；不要把派工当作实施完成。
- root 在交接前逐文件复核 749 源码，均与 prefix-03 冻结快照相同：aggregate `e14a181bff6316ab9fff597a9f0b80fe8fdeeb2c3884eea8286b35bf0fdcc631`，mismatch=[]。后续源修必须新 aggregate、新 R4、新候选，不迁移旧资格。
- 当前无运行中的本 root 直接子 agent。旧 pair `0CA81128` 两次 idle 未写计划；engineer `0587BA66` 写出 r3；design `73AD429E` 写完报告及完成 todo 后 root 取消 lingering provider；implementation `E57DCBA1` 已按用户交接边界停止，只写 checkpoint。不要自动恢复旧会话来继续未授权活动；后续工作可派 fresh agent。

### 原生清理范围

root 通过 libproc 原生枚举（540 PIDs、errno0），未发现当前 UID/本工作区残留的搜索、构建或 PG 候选，也无候选身份查询 UNKNOWN。对 prefix-03 `registered_groups` 加 worker6857/foreground6854 的 **269 个已知组**逐一 `os.killpg(pgid,0)`，全部 ESRCH/GONE，PRESENT=0、UNKNOWN=0、errors=[]；没有发送信号。

3 个后台搜索 job 工具记录为 killed/SIGTERM，但工具不暴露其 individual PID/PGID/wait/reap；不要伪造这些字段，也不以 pgrep 缺席证明 GONE。生产 guardian/worker/PG 本轮未启动，记 N/A。上述原生观察用于当前交接清理，不把历史失败回填为 PASS。

### 不可改写的历史失败

prefix-03 完成266命令（含23compile），267 `a2-full-224813` 尚无 intent；原 A2 prepare/verify 已结束，原 A3 prepare 生成 journals0..28 后 owned RSS2306867200 B、worker2265481216 B 超2GiB。没有 heap/census/中断栈，不能唯一归因 allocator/循环/某对象。

实际退出：worker -15、Guardian2、foreground1；outer classified2 只是分类。原生 cleanup GONE/reaped/errors[]，但 owner postflight AssertionError，PG_owner 尚未 accepted/returned。历史失败保持；“没有取得 PG”不能冒称成功交还。

历史284 ID的退出码已用266+18跨批诊断全部覆盖，A2/A3比较支持性通过；这不是同候选同批 FULL 验收，A4 PGNUM24672/27detectors/229责任仍须实跑。

## 4. 下一步：直接实施 r3 首候选 P

用子 agent 做实施及深度读取；root 负责范围、实证核验和里程碑推进。

- 先只改 `v25/harness/m1_b1_regression.py` 的私有 helpers/imports/_b1_prior_glue，新增 `v25/tests/test_b1_prior_lifetime_controls.py` 及私有补充审计。**Q 尚未触发，不实施 suite checkpoint。**
- 精确 canonical 流式暂存本次原 A2 expected，完整 hash/count/type/capture 成功后才释放三字段；原 A3 prepare 仍直接执行，后续从本批原 `journal-case-set.json`/`journal-requests.jsonl` 恢复，不替换为 fixture。
- 原值 recursive scan + 完整 readonly mmap 原 bytes regex，不能64KiB滑窗、不能 `scan_secrets(mmap)` 类型漏洞或 `bytes(mmap)`整份复制；保留 v24/rawJSON 等价性。所有 BaseException poison、保留现场、不释放原根；实际 fd/路径/stat/xattr/ancestor/读前后身份及 exact parsed bytes/type/ID/order/path 校验。
- 新 spill/pin/markers 独立 supplemental audit；原 phase seals 不自动覆盖它们，不改 evaluator/_FIXED/_TREES，不 bind spill 为 extra_input。
- 保留原 producer/comparator/control/command/mismatch 写出及 single-require/finally 顺序、两次独立 A2 prepare、`_request_bytes_equal`、`run_prior`/`run_a4` 原函数字节和 frozen689。不改 common、baseline、allowlist、normalizer 或冻结 oracle。
- 现有 `test_b1_prior_glue_controls.py` 包含旧 expected-retention 断言：实施前核清是否在 frozen689，不能只宣称“inapplicable”而跳过。必要时在合法范围更新生命周期回归断言并保留其余义务；发现真实冻结冲突再具名协调，不削弱验收。
- 有限控制需覆盖 exact encoding/actual shapes、超64KiB原正则、秘密/嵌套字符串、类型/循环/深度、不完整写/fsync/link/pin异常、poison、替换/元数据/symlink、wrongID/order/path、原 comparator 行为及调用寿命。不要只测试实现镜像。
- 完成后先交付可 review 源码和实际 argv/exit/results、源差异、frozen689、新 source/closure、R4 和空间配方；复杂实现按约定做一次有界 Oracle code review，并对账具体建议，不重跑本轮计划 Oracle。

## 5. 生产资格链和现有接线

有限 controls → 新 aggregate/closure/frozen689/R4 → 唯一 fresh **278 prefix** → 独立审计 → 同候选 **FULL1（284+A4）** → 独立审计 → fresh FULL2及独立验收。278含23compile，专用诊断停点 exit2，不是 PASS；FULL正常exit0。失败按 r3 原规则封存，不原样重试，不跨批拼PASS。

Q只允许由P fresh278 prefix中“仅资源失败且source/monitor/evidence/nativecleanup全干净”触发一次；任何 P FULL失败停止，不能触发Q。Q须同一bundle保留alias、在实际 caller解除四个locals、受限恢复、另起新候选全链；Q失败不自动第三候选。

现有私有模板位于 `prompt-exports/v25-m1-b1-validation-preparation-20261113-01/`：

- `finalized/prefix-03/` 是已失败旧批；`full1-03/`、`full2-03/` 是旧源码静态未跑模板，**不能直接运行复用**。
- 入口：各 lane `EXECUTE-ONCE.py`、`ROOT-OWNED-VALIDATION.py`、`PREPARE.py`、`RUNTIME-CALLER-LAUNCH.json`/`CALLER-LAUNCH.json`；读 JSON中的完整实际argv，不凭短SHA手拼。
- R4：`R4-REBIND.py`/`R4-REBIND-LAUNCH.json`，保留 exact原谓词/check_count1/duplicate-normalized拒绝/approved statement inverse；新receipt O_EXCL，不覆盖旧R4。
- `recipes/SOURCE-FINALIZATION.json` 硬编码旧 regression7023，应以新明确pins重新实例化，不自动放宽；原 source_manifest_b1 的 `v25/**/*.py` 已覆盖新test，不重复加manifest entry。
- 新各lane需按 spec→owner→helper/preflight→manifest→caller→delivery 无环重冻。`recipes/PREFIX-INDEPENDENT-AUDIT.json`/`FULL-INDEPENDENT-AUDIT.json` 是配方，reader仍需绑定实际闭合交付再生成；不要把 UNBOUND 配方当已执行审计。
- external declaration精确路径：`prompt-exports/v25-m1-recovery-external-binding-20261112-01/EXTERNAL-THIRD-EPOCH-DECLARATION.json`，4670303 B / SHA `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab`。root核1443files，archived target refs=0；重冻前仍需原校验。

保持原 owned（含liveparent）/inner各2GiB、command240s、output32MiB、start13GiB/run8GiB、scratch6GiB/5.5GiB abort、Guardian14400s/owner14430s、offline125packages/7997files/jobs1、唯一PGowner及原EPERM/UNKNOWN失败语义。不能改producer/evaluator以省峰值；bind_input/assert_stable、恢复bytes+对象、第二prepare和A2/A3 evaluator仍可能有残余峰值，实跑才证明。

## 6. 空间及可恢复归档

已归档8个旧 candidate/checks-target，原raw/commands/receipts/cargo-home/controls未删：
`prompt-exports/intermediate-archives-20261113-01/{RECEIPT.json,RESTORE-INDEX.json,MANIFEST.jsonl,VERIFIED.json,intermediates-20261113-01.tar.zst}`。

归档568715359 B / SHA `78e865eb387709445977f626c1cc9772dee9f851bf2690a335ef23b6845a755e`；manifest SHA `02f3b5328ffecd0e4f311252e374c13f6d614d4f1642d7bdc0a4038d9739a65d`；12007成员/10326文件，逐文件流式验证后删展开体，root独立核包+manifestSHA。实际回收约1.58GiB。旧target不属于当前B1 mandatory inputs，**不需恢复**；未来确需恢复时按index验包，恢复后新身份，不延续旧inode/ctime，不在运行中pack/restore。

已从批准旧artifact测得 exact canonical expected **158695957 B** / 原 expectedSHA `c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849`、224813 entries。此为只读容量事实，不是P实测。

交接时空间约14069043200 B，扣除158761493 B（payload+64KiB元数据估计）后比13GiB少约48MB；读数会变，metadata估计也不是完整开销证明。下一session先实测free并核精确reserve/mandatoryinputs，必要时按用户授权压缩安全中间物，不碰当前证据、不降门槛。空间不足只阻运行，不阻合法静态实施。

## 7. B1之后仍须推进到M1

B1双fresh完整release后按总计划 **B2 wire/process → B3 registry/launcher/六语言 → C1 provider/history/pricing/deadline → C2 spine → C3 scheduler → C4 owner/IPC/ticket → C5 compat/compile-fail → G**，复用私有准备但不得把UNBOUND材料当产品执行。

最终14主命令、19当次继承及M4当次34项、104/3168×seeds0/1/25、全部合同数量/真实证据/source-build身份、README/矩阵/偏差台账/Result/receipt/逐路径清单一致后，才可M1技术PASS并按AGENTS进行一个milestone commit/push。当前没有stage commit、staging或push。

不要止于“计划可行”或询问是否继续；在现有授权内向M1终点推进，但任何失败保持失败、清理未知保持未知，不能降低标准换绿。
