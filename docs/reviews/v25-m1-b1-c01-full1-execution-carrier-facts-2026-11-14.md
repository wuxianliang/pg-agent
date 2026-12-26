# C01 FULL1 execution carrier facts — 2026-11-14

只读事实补充，供 root/Oracle 裁决；不授恢复、重试或新机会。仅查执行载体、原父身份监视和少量具名记录，未重查原73义务，未执行生产、取消测试、审计或包修改。物理根为 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`；原启动记录绑定 `v25/m0-baseline` / HEAD `324ca7396b7f72ce5de8555766162bed618a630f`，source750/closure46 aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`。

路径简写：`C=prompt-exports/v25-m1-b1-3gib-c01-20261114-01`，`Q=C/dp2-v6/revisions/r9-schema-five`，`L=C/dp2-v6/revisions/r5-static-v3/lanes/full1`，`E=C/operator-full1-execution-01`，`D=C/operator-full1-recovery-01`。下列SHA均为SHA256。

## 1. 实际启动载体与进程链

原工具调用为 `functions.exec → tools.exec_command`；`cmd` 使用 `exec python3 -B - <<'PY'` 的 inline heredoc，先核pins/绑定/容量并写 E 内保留记录，最后 `os.chdir(command['cwd']); os.execve(argv[0], argv, command['environment'])`。未传 `tty`，依工具接口默认使用 pipes，无PTY；shell沿会话默认zsh。返回 native session **59841**、launch chunk **5dd308**，首次返回仅报告 `CALLER_EXECVE`，不是终态。原inline准入程序没有另存脚本文件；其工具调用正文保留在本会话，不将后来 `OPERATOR-OBSERVE.py` 误称启动脚本。host exec backend源码、SID、取消策略和后端parent的birth没有运行时收据，不能由PGID推断。

完整实际12项argv、完整cwd/env存在 **E/CALLER-INVOKE.json**；逐项核它与 **Q/full1-CALLER-COMMAND-final.json** 相等，仅原末槽换为实际UPSTREAM SHA `b8b8550476e986335d52aaacb3c0949248e0f0d077c3cbda22ae14fa2a7b2cb8`。向量为venv Python的 `-I -S -B -c`、完整602B bootstrap、物理root、final caller路径、6437、caller SHA、`--root-upstream-sha256`、实际SHA；未手工另跑preflight。原启动时间记录为 **2026-11-14T13:14:24.466643Z**。

shell以exec交给inline Python，inline Python以exec交给final caller；caller:49受监控运行preflight，:65–70写FOREGROUND-COMMAND/HANDOFF并重定向文件描述符后，再同PID exec原owner。**没有额外驻留operator Python/shell等待parent**；原owner本身必须驻留、监控、读管道并wait/reap Guardian，不能把此owner去掉。原工具管理进程仍是上游依赖；其PID30223的birth/具体进程类型未捕获。

| 角色 | PID / PGID / PPID | 原birth（秒,微秒） | session创建事实 |
|---|---|---|---|
| final caller → samePID owner | 34304 / 34304 / 30223 | 1794662063,735830 | operator代码无显式setsid或Popen/start_new_session；host如何设组/SID未取证 |
| Guardian | 34390 / 34390 / 34304 | 1794662069,371994 | owner:94、97记录并实际Popen `start_new_session=True` |
| worker | 34393 / 34393 / 34390 | 1794662069,875763 | 原outer:763–764 Popen `start_new_session=True`；registered_groups留有birth |

FOREGROUND-COMMAND的完整13项argv与最终owner launch的 `literal_argv_prefix + [实际ROOT-RELEASE SHA, FULL1_ONLY]` 精确一致。Guardian和worker另起session并不消除原owner依赖。

## 2. 原监视责任域与因果边界

原 `m1_b1_outer.py:597–601` 在Guardian初始化时捕获 `process_identity(os.getppid())`，即owner34304；不是直接监视agent/exec后端30223。`process_identity`原生核PID/status并返回 **pid、ppid、pgid、uid、birth**。tick:648–652重新查询该owner并比较完整dict；因此owner失踪、不可查询或owner自身PPID后变均不能被一个新session掩盖。worker的 `require_outer` 同样核Guardian完整身份、直接PPID和新鲜心跳。tick:742把owner RSS加入Guardian、worker及已知/注册后代的owned RSS；未把owner的上游parent及无关siblings计入。原0.5秒采样、3GiB、磁盘/wall约束不因载体改变。

原outer记录的直接事实是 `operation=guardian.parent_identity`、`error_class=ContractError`、`reason=b1_resource_monitor_failed`。这对应tick捕获 **owner身份查询异常**；没有保存该次底层errno/status，不能单凭这个字段断言当时的死亡信号或施事者。单纯dict不同会走另一条 `b1_guardian_parent_drift`，本次不是该记录。

最后心跳文件mtime为 **13:36:36.840542Z**，Guardian abort文件mtime为 **13:36:37.361470Z**；这些是文件时刻，不是死亡时刻。其后原cleanup明确对worker组34393发SIGTERM，原worker actual **-15**、classified **2**，all_registered_gone=true、errors=[]。这条已记录SIGTERM是Guardian清理worker，不能反推为工具杀owner的信号。原owner completion/command-result缺失，前台及Guardian最终actual exit仍UNKNOWN。恢复检查92个历史目标均ESRCH，只证明较晚的当前缺席，不补原reaped/wait证明。

**未证明的因果**：会话生命周期显示Cancelled/原工具session后来Unknown process id，与上述父身份失败相容；但无取消事件的精确宿主时刻、signal发送者/对象/方式、owner wait status或host清理跟踪。因此不能证明“取消导致owner死亡”，也不能排除其他使原生身份查询失败的原因。原进程持续运行远超过工具首次yield，首次yield本身不是终止证据。

## 3. 非驻留launcher的已有能力与最小待证项

本次inline exec已经不新增驻留operator parent，但**不具有已证明的agent取消隔离**。在本次operator记录、冻结caller/owner及B1 harness的窄范围搜索中，未找到已经验证可隔离此exec会话取消的非驻留生产launcher；现有 `start_new_session=True` 都用于原受监控子进程，不能当作上游取消隔离保证。仅用 `&`、nohup或setsid也不能从现有证据推出host不会按登记进程、进程树或其他域回收。未检查/证明宿主取消实现，亦无全仓库“不存在”的断言。

理论上，外部非驻留提交载体可在**原owner身份捕获之前**完成自身退出/重父化，再exec完整原caller，保留source750、固定argv/cwd/env、同PID owner-tail、采样/预算与原owner驻留责任。但若提交者在owner身份已冻结后退出，owner PPID变化即可使完整身份比较失败；仅让worker/Guardian另起session不够。这是候选条件，不是现成可用性或生产授权结论。

若root将来另行裁决并授权验证，只需要**一项metadata/process-only有限控制**：在独立scratch使用无业务的有限寿命toy parent/child链，复现拟选提交载体与实际工具取消边界，捕获提交前后及取消前后的PID/PPID/PGID/SID/native birth、完整argv/cwd/env、wait/exit与本地流；验证提交者已退出后身份稳定、无额外驻留monitor、取消不会回收toy owner、toy owner仍能监控并reap自己的child，最后清洁终态。不得用此控制运行原caller/preflight/PG/provider、改冻结schema或放宽parent监视。它只能判定该载体在当前宿主的取消行为，不能倒推本次因果，也不能创造/恢复FULL1机会。本回合未执行此控制。

## 4. 精确证据pins

完整argv保存在指向的原文件中，未复制或重新哈希原证语料；本次只对下列具名小文件核pin。代码行号以上表对应字节为准。

| 路径 | bytes | SHA256 |
|---|---:|---|
| E/CALLER-INVOKE.json |2980|211c69426124c70ca1b3d9a091e86f3c48cd80a16701d6dc2025ea6472d194df|
| Q/full1-CALLER-COMMAND-final.json |4539|4ce18738791de74adeab4f04d4c04d5bb932b2ed8845c0ebbfec436af79903ed|
| Q/full1-EXECUTE-ONCE-final.py |6437|a7f77dcadf3f8333d5cf0eb2c2ccbc3062e94df19c8075286e7821629f5269cc|
| Q/full1-ROOT-OWNER-LAUNCH-v2.json |4360|188d969cee6a2a2f977caf6de3ffbe1d8ec2feb0f5819278af0790d6d6b3d1cf|
| Q/full1-ROOT-OWNED-VALIDATION.py |15684|0bc8040ae2fbc16b2c1652fc5a7ac2c6e28a8459ff010d3ac69bf534c4cc48fd|
| L/execution-01/FOREGROUND-COMMAND.json |3998|539892f6d284e314a904a84679acb8a942558180eba1bb1cd5c444400d82ac96|
| L/execution-01/HANDOFF.json |536|5cc16eb2dcb0928d6c8dbd9d1d42de63a2652e8b60b14a0793a8fdaafb2332b4|
| L/run-01/owner/command-intent.json |78194|2254dc19356574a4a4c2bb1b4ad894b3ad6f2611fdc60b95e8ca64b8563a0114|
| L/run-01/owner/command-spawn.json |76396|8ad3fa0acdc9914f9180af5afdf3e064fde5422cc5033507fda8254d87d427cb|
| L/run-01/guardian/guardian-capability.json |1137|988dabc31da8038b919e7350752735d4dff9a65fd9c25877affb825049f3bfbf|
| L/run-01/guardian/abort-before-cleanup.json |7959|84597cb1ee4607adc7a1d215ce556341ff821f9e6a96877a77944079d7c9e415|
| L/run-01/guardian/outer-result.json |49886|552877be468f07c0153c5119f5ab2cc9f10ccb71eaf1140f6bd390d9439676b0|
| D/RECOVERY-CHECK.json |19399|819dd2ef532a185988979721da9068e29de2bc71854503368e08a18c4e85f647|
| D/FULL1-PRODUCER-SEAL.json |3825|858f8f409cf864c6308ad5343165743ad93b208c2cd93fd1f85f9dc6f0106502|
| v25/harness/m1_b1_outer.py |59376|d714d66db96b71f9a7a9d11cec744a3fa08770071c4e66b99e436fabc4dc9af1|
| v25/harness/m1_b1_process.py |38857|63534dcfd4ff79d8ce82760753d42453bc353e91def224a9118824e480676ff4|

本报告不改变失败producerseal或任何缺失终态，不是独立73审计或root接受。未改源码、封存包、计划、coordination或89FD输出；未执行Git操作。
