# C01 carrier 唯一资格失败事实 — 2026-11-14

**FAILED_UNQUALIFIED_STOP_NO_RETRY。** setup02静态接受后，唯一目标调用实际exit1，失败发生在START/launchd bootstrap之前；本次job提交数为0，仍是已尝试、失败、未合格，不自行退款或授权重试。实际host cancel、child wait7、owner17、存活跨取消及清理条件均未得到资格证明。后续EPERM祖先边界/机会处理由root按具名权威裁决；本报告不修改任何不变量或授新机会。

输入：ROOT-CARRIER-STATIC-ACCEPTANCE.json1573B / 0dafb554cb3f2255498ac2ffe6ab43040ef5077c380402552492e92745abff9e；独立静态收据10618B / 806f52fa38668aac914222feace0557804ca3dc88f6ee9be7ee1effdfb2c457d；SETUP-SEAL.json6591B / 0e18200c2c0799fe9e2c2764602f3325800cd2ca285aa550ea9961ed11246bcb。只复核当前失败所需COMMON/TARGET源码pin及直接原证，不重复旧19,229成员/已接受静态域。

原qualification-01精确10成员：OP-release.claim、ROOT-QUALIFICATION-RELEASE.json、OP-submit.claim、SUBMIT-DOMAIN.{stdout,stderr}、BEFORE-JOB.{stdout,stderr}、FAILURE-submit.json、stdout.log、stderr.log。两日志仍空。release固定目标4B81F6F9-CFB9-41C4-9D68-2A1D7B9E3413、setup02 SHA、one_attempt_only=true/nonproduction。root报告release actual0；本审计核release原件，未另查root的原生release退出记录。

TARGET-WAITER.py:16–20先执行只读domain和label查询并保存raw，其检查已通过，随后:21构造START.json参数。Python先求值dict：自身identity成功后，在ancestors(os.getppid())遍历中COMMON.py:89调用identity(1)，:48返回n=0/errno=1(EPERM)，:50拒绝。参数求值未完成，所以START的put未调用；下一句:22 bootstrap未到达，亦没有ADAPTER/exec.claim/READY/toy。COMMON.operation:131–135保留FAILURE-submit后重抛，原生调用退出1。

FAILURE-submit.json165B / b756a22ad97e7b68198c457f88e514dcf4971725f52217faf530fa89ceacbb8e：status=FAILED_STOP_NO_RETRY，error=`native identity unknown/zombie: (1, 0, 1, 0)`。该元组为(pid, returned_bytes, errno, BSD.status)。status0是未收到结构时的零初始化值；**不是PID1僵尸、消失或死亡证据**。已保存原错误与traceback，不提升权限、不再查询PID1、不截断祖先链或弱化原身份要求。此处为何查询到PID1可由遍历代码说明，但中途祖先完整记录没有落盘，不能虚构其PID/身份列表。

已恢复原生工具证据，不依赖agent摘要：仅定向读近期目标rollout `rollout-2026-11-14T23-39-28-01a1dab6-b286-79d3-af5a-6b37adc70beb.jsonl`。第33行custom_tool_call与第36行output共享call_id `call_46ab849750cf4c8180e8b45b7602e230`，精确冻结TARGET-WAITER/setup02 SHA、tty=false/login=false；嵌套exec_command原生结果exit_code=1，chunk_id=d3b5b5、wall_time_seconds=0.018067833及原traceback明确:21→ancestors→identity(1)。两条原始JSONL记录已独占提取并pin；不把functions.exec本身“Script completed”当目标exit0。provider session UUID为01a1dab6-b286-79d3-af5a-6b37adc70beb；host target UUID由root指定并以精确命令/释放指令关联，该provider记录自身不含agent_run host-ID映射，此边界明确保留。未扫描全历史、未使用root rollout01a1d44c或agent_manage摘要替代native输出。

原提交阶段仅保存domain/label查询raw，没有单独退出JSON；“原domain0、原label113被接受”来自对应代码require已通过且traceback到达:21，不能冒称原native query退出对象已落盘。独立审计另执行**一次**`/bin/launchctl print gui/501/org.pgagent.c01.carrier.q01.20261114.03771415a2d186f7`：实际113，stdout空，stderr精确Could not find service及gui501。raw和查询记录存于新审计目录。这只证明查询时label缺席；不是cleanup、wait/reap或原job终态证明。

没有START、BOOTSTRAP、exec.claim、ADAPTER-EXEC、READY、CANCEL-ARM/RETURN/host raw、CHILD-WAIT、OWNER-EXIT、TERMINAL、QUALIFICATION-RECEIPT或失败cleanup/removal收据。没有实际host取消或toy启动，不能宣称取消隔离/child7/owner17/资源或清理通过。没有信号、bootout或新资格。production替代FULL1没有执行/授权；qualification失败与零bootstrap分列，不擅自恢复资格机会。新观察不证明旧FULL1的Guardian parent_identity失败原因或取消因果。

新私有目录：`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/independent-carrier-actual-failure-89fd-01/`，0700/0600/O_EXCL。ACTUAL-FAILURE-FACTS.json、NATIVE-TARGET-{CALL,OUTPUT}.jsonl、NATIVE-TARGET-PROVENANCE.json和LABEL-ABSENCE.{json,stdout,stderr}给出完整精确pins。原producer/setup/失败证据均未修改。一次审计采集中的“预期11成员”计数假设已纠正为实际精确10成员；已有label查询和native提取原件直接复用，无重复查询或覆盖。无修复/重试、资格/生产、PG/provider/Git/Oracle或旧成员重审。
