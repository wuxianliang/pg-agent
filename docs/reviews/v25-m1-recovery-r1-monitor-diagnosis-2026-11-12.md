# v25 R1 monitor placement diagnosis — 2026-11-12

结论：**批准的 PS 操作在本机 guard 外可用；放进原样 OS network guard 后，纯能力探针在 `ps.spawn` 被拒。R1 的新增 monitor 放置与该 guard 不兼容，是有实测支持的入口接合阻断；不能据此宣称平台整体缺少 monitor 能力。** R1 仍 FAIL / 未 release，B1 UNVERIFIED，M1 INCOMPLETE。本次没有修源码、重跑 R1 或执行任何 controller/worker 控制。

本报告按 recovery plan §3.3、§3.16及动态协调日志作有界诊断，不作一般 review。仅写本文及新私有目录 D：

`prompt-exports/v25-m1-recovery-coordinator-monitor-20261112-01/`

## 证据绑定与原运行核对

物理 cwd：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`。原 R1 根 P 为该根下 `prompt-exports/v25-m1-recovery-r1-entry-20261112-01`。

- 读取并核 SHA 的 R1 终稿：`docs/reviews/v25-m1-recovery-r1-result-2026-11-12.md`，SHA256 `94f2b134923a90a1ae082bb6af4a09dc0359453d02238f5b22fdfb652413b3a0`。
- 只核 manifest bytes SHA：`P/DELIVERY-MANIFEST.json`，`59b26ee16534f887178d8ed25b2a9e6c08c20debd8828557f2da87b2bf563f60`；本诊断没有重做 delivery exactset 审计。
- 协调者另已报告在 `prompt-exports/v25-m1-recovery-r1-independent-audit-20261112-01` 独立执行审计：actual exit0 / stderr0 / PID=PGID89981 / reap / groupGONE / cleanup[] / 842800791ns。此为协调者交接事实，本诊断不重复其审计，也不将其算作本次探针结果。
- 独立比较原 `run-01/CANDIDATE-BEFORE.json` 与 `CANDIDATE-FAILED-AFTER.json`，精确整数及全部内容相等；740 source / 762 readset，source rows canonical 摘要重算为 `700c49c6516d552aff7614eb5c91a386cc0afb1b9d81f03ea99d54b09476785c`。本次没有再次展开全部当前源码/读集/xattrs；该完整域由协调者独立审计负责。
- 读取原 driver/controller 的 launch/command、terminal、stdout/stderr 和 owner-source，核 terminal raw size/SHA 与保留 partial 一致，原 owner-source 与当前 `m1_b1_process.py` 同 SHA `833cc26ef9f1e5b1af7d5e5e05005ca63830e904a881a18228e42075fdd6fdc3`。22个具名原文件的 bytes/stat 在本次前后相同；完整身份在 `D/execution/STATIC.json` 与 `SELECTED-AFTER.json`。没有对原证据作任何写入。

| 原运行对象 | 实际核对结果 |
|---|---|
| recovery driver | exit1；PID=PGID80976；原始 observed/validated 后为 `r1_owner_failed`；stderr0，空流 SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| 首 controller | exit−15；PID=PGID80983；stdout/stderr均0；bootstrap未观察到；birth NOT_CAPTURED |
| 首失败 | `b1_resource_monitor_failed`；`operation=ps.spawn`；`error_class=PermissionError`；采样0 |
| 原 cleanup | driver/controller 均 leader_reaped=true、groupGONE、cleanup_errors=[]；controller TERM requested=true |
| 原 monitor cwd | **P**。`ps_snapshot()` 没传 cwd，继承 recovery driver 的 cwd；controller target 的 cwd 才是 `P/run-01`。原分析 JSON 的 monitor_cwd 错误已由 R1 终稿§4纠正，原字节保持 |
| 原异常信息 | errno / filename / exception text 全部 **NOT_CAPTURED**；本次探针不回填原运行 |

原完整 actual argv/cwd 保存在 `D/execution/STATIC.json`，分别取自原 launch/command，并与 driver 原始 observed argv/cwd核合。原有限 owner 在 guard 外的 RUN.py 中可正常采样；RUN.py 启动的 recovery driver 在第一层 sandbox 内，其内部 owner 同样受第一层 guard。controller 的第二层 guard 仅是 intended argv；没有 bootstrap 证据证明其已经建立。

## 两次能力探针

只执行一次以下诊断命令，实际工具 exit0；没有相同重试：

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -S -B prompt-exports/v25-m1-recovery-coordinator-monitor-20261112-01/RUN-PROBES.py
```

cwd 为上述物理根。launcher/finite owner PID92597，位于 guard 外。两个有限 target 使用完全相同的 `PS-PROBE.py`、批准解释器、cwd=P及清洗后的私有 HOME/XDG 环境；第二次仅在外层增加原 `guarded_command()` 生成的前缀。完整实际 argv/env 和 launcher 身份保存在 `execution/ADMISSION.json`、各探针 `COMMAND.json`、原 owner intent/spawn/terminal。

```text
# target 1
/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12 -I -S -B <D绝对路径>/PS-PROBE.py
# target 2
/usr/bin/sandbox-exec -p '(version 1)\n(allow default)\n(deny network*)' <target 1 完整argv>
```

上面的 `\n` 表示 argv 中实际换行；profile 无尾 LF，SHA256 `9c5b74ccb7b1548dff667033de6f0b70fd71aa836247c164b64ba8bfdaeb4a3b`。没有放宽规则、添加 socket allowlist、替换监视器或运行 network canary。

两个 target 均只尝试一次原批准操作：

```text
argv=['/bin/ps','-axo','pid=,ppid=,pgid=,rss=']
env={'PATH':'/usr/bin:/bin','LANG':'C'}
stdin=DEVNULL; stdout=PIPE; stderr=STDOUT; cwd省略（继承P）
```

采用原2s读取期限、1MiB采集上限及有限 wait/cleanup；外部原 finite owner负责15s target期限、资源采样、reap及group观测。其自身必需 PS 采样始终位于 guard 外，不是额外 capability target。探针没有加载原 R1 bootstrap 的 Python process-audit hook，因此相同拒绝可在没有该 hook 时复现。

| 观测 | guard外 | 原样guard内 |
|---|---|---|
| wrapper PID=PGID | 92658 | 92661 |
| wrapper exit / elapsed | 0 / 38278000ns | 1 / 34281792ns |
| wrapper stderr size / SHA | 0 / 空流SHA | 0 / 空流SHA |
| PS PID / PGID | 92660 / 92658 | 未获得handle，均null |
| PS exit / reap | 0 / true | null / 不适用（spawn抛异常） |
| PS异常 | 无 | `PermissionError`，`operation=ps.spawn`，errno=1，filename=`/bin/ps` |
| PS异常原文 | 无 | `[Errno 1] Operation not permitted: '/bin/ps'` |
| PS合并输出 size / SHA | 9902 / `08ec540d29578f62368f61609557666cea8471214d9aeb18908e8ca000d12a56` | 0 / 空流SHA |
| wrapper cleanup | reaped / groupGONE / errors[] | reaped / groupGONE / errors[] |
| owner monitor/resource failure | 均null | 均null |

PS的 stderr 按批准操作合入 stdout；**没有单独 PS stderr 流或其独立SHA**。表中的 stderr0 是 wrapper 的真实独立stderr；spawn失败没有 PS child stderr可补录。PS合并输出原字节以base64保存在 wrapper stdout，同时提供解码后的 `ps.combined-output`。groupGONE 是原 finite owner 在同次收尾的观测，不是稍后回填。

准入 free=9091969024 bytes；两个原 owner 样本 free分别9091923968、9091837952 bytes；结束 free=9091792896 bytes，均高于8589934592。结束私有文件allocated=221184 bytes；脚本在边界检查private128MiB与总1800s，原owner保留free-floor和原监控/清理规则，两个target均按15s/output32MiB收紧。PS内部输出另限1MiB。本次没有扩大原owner限额或声称建立新的硬内存上限。

`/bin/ps` 实际mode04755，SHA256 `3bbba882e30d91fc4ff6e6844ca7c59fef4351b9a3fea35dca55708d6d487d1c`。setuid位是静态事实；本次不改变它，不推断具体内核拒绝机制。

## 支持的修正方向与证明限度

最小受支持方向是**恢复 host-side finite owner/monitor 与 guarded execution target 的边界**：需要PS监视能力的既有 owner留在继承sandbox之外；执行目标继续使用未改动的批准guard、实际root/bootstrap绑定、原监控集合和有限cleanup。不能通过允许PS特权、改guard、删除采样、忽略异常、换monitor或直接标UNVERIFIED来制造入口通过。

只移出 `RUN.py` 启动的 recovery driver **不足以构成完整R1修复**。静态源码 `v25/tests/test_b1_recovery_controls.py:118` 的 `execute()` 总是guard target；`:208` 的正controller又调用同一函数启动worker。因此，即使第一层owner恢复，guarded controller内的下一层owner仍会从sandbox内调用PS。后续正式修复必须逐层绑定driver→controller→worker的owner位置与实际guard边界，并保留两层入口、18例原正负控、零业务spawn及全部原验收义务；单独删一层guard没有得到本报告授权。

本次只支持上述边界修正方向，**没有验证完整补丁设计、嵌套sandbox能力或controller/worker成功**。若既有接口无法在保持这些义务时表达外部ownership，应先提出具名窄接合变更，由协调者裁定后形成新候选；不能临时引入fallback monitor或泛化新框架。任何源修都须新候选及新的正式R1派工，本报告不授权重试、不预授PASS，也不改变后续外部device与full存储前置阻断。

两次同脚本对照排除了“本机在guard外也完全不能运行批准PS”的解释，并复现了guard内同操作的spawn拒绝；这足以定位当前接合的不兼容。原R1 errno/birth缺口仍在，原失败完整OS因果链与第二层sandbox实际状态未证。没有做provider/PG/Cargo/restore/pack/Git写操作、网络socket或业务child。本任务未写原源码或历史私有原件；实核前后不变仅限上述22个具名文件，不声称整个prompt-exports稳定。同期独立存储维护不属于本诊断读集或写域，也未读取其归档根。

诊断过程回执为 `D/execution/PROBE-RECEIPT.json`，SHA256 `515bc4ac1ecdbb8646fb0e89f6efab512f665c15968544a38bb4f5cd796c07be`。最终独立诊断回执 `D/AUDIT-RECEIPT.json` 在本文完成后以O_EXCL新建，记录本文的外置reportSHA、实际两次结果、证据哈希及受检原文件不变；不包含自引用hash，不替代协调者已完成的delivery integrity audit。上述命令仅供复核入口识别；本次目录已存在，脚本拒绝覆盖，未授权再次执行探针。
