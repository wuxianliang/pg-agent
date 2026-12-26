# v25 M1 B2 固定 process API 探针结果（2026-11-11）

结论：固定 API 可行性通过；B2 正式实现/合同验收仍 INCOMPLETE，M1 INCOMPLETE。本记录不授 registry/launcher/B3 资格。

RepoPrompt pair：`A5FBAF53-541A-4052-A048-882AF71126BB`，已 Completed。未改 ROOT 产品源码、依赖或历史期望；无 PG、provider、联网、安装、Git 写入或自动重试。

## 两次独立授权的真实结果

01：准备控制器因 `unreviewed_ancestor_cargo_config` exit1，Cargo/guard/API 均未启动。原失败与 433 项 manifest 原字节保留，SHA `218419ca0d14feae53e33b2bd3e02df4b81d4bee837d6d6386be38f240d73237`。这不是 API 不兼容证据。

02：使用新 `/private/tmp` 下 0700 空 cwd，核全部祖先无 Cargo config，以绝对 manifest 及私有 HOME/XDG/CARGO_HOME/target 执行。四个 payload 文件与01逐字节相等。固定 Tokio1.54.1/rustix1.1.5 离线编译；9 条实际命令均 exit0，OS 拒网自测成功。alive 主进程及后代忽略 TERM；exited 主进程先 exit0/reap，后代继续持 stdout/stderr。两场景均验证 TERM 后两管道 pending，rustix 整组 KILL 后直接 child reap、双 pipe EOF、OS ESRCH/groupgone。不宣称 wait 非直属后代。

02 原证据：`prompt-exports/v25-m1-b2-process-api-probe-20261111-02/`。完整 MANIFEST 3742 项，SHA `0dad6d74296fa4476dac98157155a0536a12b8b55e46d4eff840fec8bd36cf8e`。实际本地探针累计约1.381秒，编译不计入60秒本地预算；观测最小 free30952640512bytes，运行采样新增峰值127717376bytes，最终封存新增129294336bytes，均在原阈值内。空cwd前后 identity 完全相同、仍为空，经核后删除；12自有登记进程组全部消失。

## 协调者独立验收

`prompt-exports/v25-m1-archive-resume-coordinator-20261111-01/b2-probe02-independent-01/audit.py` 实际 exit0、stderr0、审计组gone。重核3742精确工件（2855文件/887目录）、18份raw logs的size/SHA、9条准确命令/退出/配置/环境/期限、521文件引用、批准125包7997源码及exact set、实际二进制/lock/metadata/固定版本、四payload原bytes、01manifest未变、12组及四业务PID当前消失、cwd身份/删除、OS guard与资源记录。

独立结果 `result.json`：1017bytes，SHA `510cce59b321fe0a81b5729a8980a27c82adabba753f694722e33fae229386aa`；实际执行记录 `command.json` 保留argv/cwd/PID/PGID/exit0及独立stdout/stderr的size/SHA。未重新运行探针，未新增一般review。

正式 B2 仍依赖 B1 放行，之后须完整 v1/v2、字节上限、stdin不读、后代持pipe、signal/异常退出与有限清理分类实跑，不能用本探针替代。历史01失败及全部归档继续保留；读取已压缩材料先restore并核迁移映射，不直接重跑旧inode断言。
