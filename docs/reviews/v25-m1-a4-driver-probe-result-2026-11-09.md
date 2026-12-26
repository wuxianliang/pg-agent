# v25 M1 A4 固定 driver 早期探针协调结果（2026-11-09）

**PASS_EARLY_CAPABILITY_ONLY：固定公开 API 与协议状态见证的可行性经协调者独立复跑确认。正式 A4/HostDb 未实施、未验收；M1 INCOMPLETE。** 本结果只对应计划§6.2要求A1后尽早开展的探针，不替代A2依赖或正式SQL/clock gate。

新 RepoPrompt pair：`6F19DDF9-BD9E-4DD3-98BC-5B3514CD1AC6`，已Completed。worktree/branch/HEAD保持用户指定值；探针全部位于新私有scratch，没有受控产品源码改动、提交或推送。A2由另一个pair并行实施，探针使用302文件私有fixture快照，与A2源码变化隔离。所有PG fixtures串行，当前均已关闭。

## 证据与精确结论

E=`prompt-exports/v25-m1-a4-probe-20261109T131059Z-c549ccdc`；C=`prompt-exports/v25-m1-continuation-coordinator-20261109-01`。

- 固定`tokio-postgres 0.7.18`的公开`Config::connect_raw`可接收`AsyncRead/AsyncWrite`包装器；实际Z帧交付记录状态与本地交付计数。该计数不是PG协议序号，transport交付也不能单独证明driver消费。
- 原源码`Transaction::commit/rollback → batch_execute`成功分支只在消费ReadyForQuery后完成；stock API丢弃状态字节。SQL ErrorResponse可早于ReadyForQuery返回，不能作为Idle证明。
- 串行current-thread路径中，成功future、当次I、对应完成检查点、无driver终止事实及独立`pg_stat_activity`见证共同支持本批结论。正式HostDb必须采用实际协议状态见证或等价已证边界，不能退回stock future＋本地布尔状态。
- 协调者已完整读取Rust探针/Python审计源码，并在C/`a4-probe-independent-03`独立实跑：外层owned group、180s期限，实际exit0、无timeout/cancel、group清理通过；精确15事件全部执行，12次fake尝试中4准入/8拒绝，另3次只观察，真实外呼0。
- 原LOGIN的两个产品PID始终关联观察；audit连接只属fixture。允许fake准入的边界两连接均实际idle且无打开事务。取消后即使实际rollback到I仍Poisoned；服务端终止和rollback失败不恢复资格；故意未关闭事务时T与检查点漂移阻止stale Idle准入。
- 最终fixture状态CLOSED、cleanup_failed=false、runtime_removed=true；产品关闭后审计行集为空。协调者逐事件核对精确ID/原stdout/stderr size和SHA，并在执行后重新逐文件核E的11,778文件精确集合、内容SHA和mode，原bytes未变。

| 工件 | SHA256 |
|---|---|
| C/`a4-early-capability-independent-result.json` | `c37a73bea15895b3656d7d2843d7e9f1641040f1a9970d1ff8eb8b903d37452f` |
| C/`a4-probe-independent-03-command.json` | `cb3ac6765e695778584915aabd27b6275108cc31ee3add21b05e6a65043c74e5` |
| C/`a4-probe-independent-03/product-result.json` | `19dd788bf1fef1e0259beda0e4f8ec95bc0f680139775c1c152c707d5b056191` |
| E/`final/evidence-index.json` | `527b42f4d911646e95f93a4689743c8ae1e2c6683b1534fc4a3cdee6784b7c4b` |
| E/`build-02/build/identity.json` | `f7565afd7975e9a9c8bf604eecc320cc672f0bd84b3d59cc57609e2f35ed5431` |
| E实际binary | `b9bddaa5058972f39e673ade993b0bca90714e290b32592b35bdd615f95a9777` |

完整15事件集合、argv、运行时工具/源码/binary身份和每条实际观察见上述原始JSON，不以本表代替记录。实施方15项PASS属于run-01；协调者独立PASS只属于independent-03，没有拼接不同候选或批次。

## 保留失败与正式A4必须处理的限制

- independent-01实际exit1/0case：当时磁盘仅约1.8GiB，原PrivateFixture的2GiB门槛拒绝。未改门槛，原失败保留。
- independent-02实际exit1/0case：协调者父进程PATH遗漏uv。修正为已验证的绝对目录后重跑，不回填失败记录。
- 实施方最初Cargo祖先配置重定向失败与修复批次均保留。其成功build脚本没有独立pre-exec自身字节receipt，不追造该证明；正式A4构建必须完整捕获。
- 探针runner在异常部分行/关闭读取情况下存在已识别的无界read风险；本次独立运行使用已有owned外层期限。正式受控fixture须修复并验证失败清理，不能把这份scratch原样视为生产runner。
- 当前只覆盖串行无流水和server terminate导致driver Err，未单独注入driver task abort/未知终止、所有E字节/分片/畸形帧。正式owner必须监督这些情况并保守停止。
- 只有合成能力SQL；九reader、R15、11函数、完整clock/lease、SQL-LIFECYCLE与PGNUM产品来源差分仍归正式A4，依赖A2。恰两条产品连接与零新SQL/RPC边界保持。

后续使用同A4 pair继续正式实现；保留E封存原候选与报告，不改其原bytes。SQL_LOAD_ORDER=N/A；没有阶段commit。完整M1、14主命令/19继承/当次M4尚未执行。
