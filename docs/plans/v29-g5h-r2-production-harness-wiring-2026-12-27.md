# V29 G5H-R2 — Production Harness Wiring 计划（Oracle 最终版）

**日期：** 2026-12-27  
**基线：** `main` / `b077aa71`（R1 durable S1 dispatch idempotency，18/18 PASS）  
**来源：** RepoPrompt Oracle（chat `untitled-chat-C008E0`，干净 R2 选择上下文；plan 模式 watchdog 失败后改用分段 chat）  
**LoopX goal 建议：** `v29-g5h-r2`

---

## 1. Goal

**Objective：** 在显式 opt-in 下，打通真实 Cordis driver → RuntimeWorker → HarnessGateway → R1 T1/T2 → G5 → Cordis settlement → 后续 run 驱动的完整闭环，保持持久化幂等与单一结算权威；默认不激活生产路径。

**完成判据：**

1. 真实 PG + G5 跑通 `model → tool → model → terminal`，C17/Rust/MoonBit 正常 lane 均通过。
2. stream state 与 recorder 身份均由正式权威路径提供，无 fixture 补行、合成身份或直接 DML。
3. 每个 fresh attempt 最多一次 `execute_step`；重复、并发、ACK loss、crash、stale 均无重复执行或二次结算。
4. `withheld` 全分支有明确 continue/stop 语义，无未捕获异常、忙循环或伪造 unknown。
5. ACL、连接状态、身份漂移、缺失依赖负例全部 fail closed；G4、V25 projection、R1 18/18 及既有 stage 回归全绿。
6. 独立 review、机器证据、偏差台账回写；新增 SQL/路径须先授权。**不包含** production activation、锁优化、H1–H4 整体关闭。

---

## 2. Oracle 裁决（A–E）

- **A. Worker 接线：** GO，显式 opt-in；按 effect kind 路由，`model_call` 走原 gateway，S1 `tool_call` 走 Harness，禁止失败 fallback。
- **B. withheld：** 必须改 Worker；已确认提交或 replay 才继续驱动，pending/unknown/conflict/commit 不确定则停止等待恢复，不得二次结算。
- **C. `run_stream_state`：** 必须解决；由 G8-S/run 生命周期提供幂等窄 writer，首次 admission 前确保存在；不得 fixture、直接 DML 或静默跳过投影。
- **D. Recorder 身份：** 必须新增可信 builder，从真实 claim、pin、catalog、episode、budget 构建并交叉验证；缺失/不一致 fail closed。
- **E. 事务与部署：** 保留 R1 约束（同 writer、`autocommit=False`、IDLE、A5-P grant）；全局 advisory lock 暂不优化，但记录持锁时间与吞吐基线。

---

## 3. Todos（LoopX 可直接 add）

### R2-00 审计（P0，阻塞）

`text`：`R2-00 审计 RuntimeWorker→Cordis→Harness 的真实接线、身份字段来源、stream 初始化 authority、ACL 与事务边界，冻结 R2 接口和逐文件写域，交付可复跑的 live preflight 与 GO/NO-GO 报告。`

- 写集：`docs/reviews/v29-g5h-r2-00-integration-audit.md`、`v29/tests/test_harness_runtime_preflight.py`
- 验收：preflight + `test_harness_dispatch_live.py`；真实 scratch PG 逐字段证明 claim/binding/generation/pin/catalog/budget/snapshot 来源与权限；冻结接线方案；R1 18/18。
- 停止：无权威来源、连接隔离不可证明、live 环境缺失或 R1 回归失败；允许 NO-GO。

### R2-01 stream 初始化 writer（P0）

`text`：`R2-01 通过 additive migration 提供 run_stream_state 的幂等窄初始化 writer，绑定真实 run 与调用权限，完成 registry、manifest、并发及越权 live 验证，不修改冻结 SQL。`

- 写集（拟，R2-00 冻结）：`v29/cordis/schema_v5_stream_init.sql`、`stream_init_ddl_manifest.json`、`v29/migrations.py`、`test_stream_init_registry.py`、`test_stream_init_live.py`
- 验收：两轮 clean scratch、重复/并发只一行、不重置序号/producer/sealed、外部 principal/非法 run/生命周期拒绝、advisory-first 锁序。
- 停止：未授权、版本冲突、需改写冻结 migration、扩大通用 DML 或改变既有 stream 语义。

### R2-02 可信 attempt identity builder（P0，可与 01 并行）

`text`：`R2-02 实现可信 S1 attempt material reader/builder，从真实 DriverStep token、Cordis claim/pin/episode、G5 catalog 和受信 budget 构造逐 attempt 的 adapter、recorder 与 dispatch composition，完成身份漂移负例及 live 交叉验证。`

- 写集：`v29/runtime/harness_runtime_identity.py`、`harness_composition.py`、`test_harness_runtime_identity.py`、`test_harness_runtime_identity_live.py`
- 验收：prepared request 过 `verify_prepared_request`；核验 epoch/run/generation/binding/pin/三 digest/state revision/artifact-build-admission UUID；缺失/跨 run/过期 pin/budget 漂移/伪造 attempt 全拒绝、零 G5；builder 返回时 writer IDLE。
- 停止：需合成身份、硬编码 revision/digest、UUID 推 digest，或未授权新读权限。

### R2-03 durable 驱动决策合同（P0）

`text`：`R2-03 为 durable Harness 结果增加显式闭集驱动决策，区分 committed、verified replay、pending、unknown、refused、conflict 与 commit_unknown，保持 settlement=withheld，禁止 Worker 通过 disposition 或错误字符串猜测是否可继续。`

- 写集：`v29/runtime/gateway.py`、`harness_gateway.py`、`harness_dispatch.py`、`test_harness_runtime_decision.py`、`test_harness_gateway.py`、`test_harness_dispatch.py`
- 决策表：已提交确定结算/可信 replay → continue；committed unknown/pending/unknown → stop_recovery；stale/conflict/refused/integrity_error → stop_rejected；rollback/commit_unknown/replay_unavailable → stop_recovery；G4 eligible 保持原路径。
- 验收：所有 Harness withheld 禁止 caller settlement；覆盖 pre-admission `_error()` 默认 eligible 漏洞；R1 18/18 不回退。
- 停止：无法区分已提交失败与准入拒绝、需伪造 receipt、依赖 residual_debt 猜测提交、破坏 G4 兼容。

### R2-04 Worker 驱动语义与 opt-in 路由（P0）

`text`：`R2-04 实现 RuntimeWorker 显式 opt-in 的 model/S1 tool 分流及 withheld 驱动状态机，保持 V25 projection recovery 优先，禁止二次 settlement、异常降级为 eligible unknown 和失败 fallback，完成确定性 Worker 分支矩阵。`

- 写集：`v29/runtime/worker.py`、`v29/runtime/harness_runtime.py`、`test_harness_runtime_worker.py`
- 验收：默认构造不变；model 原 gateway、S1 tool 注入路径；已提交继续 refresh/observe，停止分支立即退出、无忙循环、trail 可判定；withheld 后 `driver.settle=0`、post-send projection=0；异常/非法返回保守停止；G4/GC-08 回归。
- 停止：绕过 projection recovery、改 G2 settlement、允许降级执行、任何重复结算。

### R2-05 真实 Runtime composition（P0）

`text`：`R2-05 实现显式 opt-in 的真实 Runtime composition，接入 CordisSqlDriver、stream 初始化、逐 attempt identity builder 和 compose_harness_dispatch，落实专属连接生命周期、authority 校验及失效隔离，完成真实 PG 接线 smoke。`

- 写集：`harness_runtime.py`、`cordis_sql_driver.py`（仅 opt-in 接缝）、`harness_attempts.py`、`harness_dispatch.py`、`test_harness_runtime_composition.py`、`test_harness_runtime_smoke_live.py`
- 验收：真实 run → claim → stream ready → adapter/recorder → T1 → T2 → committed；C17 smoke；writer/observer 分离、T1/T2 同 writer、autocommit False/IDLE、T2 内无 observer/第二连接；逐 attempt 重建 composition；修复 T1 `_rollback()`/`_discard()` 递归与 T2 discard 传播；principal/run binding、V25 obligation 排斥、recovery 优先；stream 初始化失败不进 admission。
- 停止：authority 隔离不可证明、需绕过既有 writer/冻结 SQL、连接失效仍执行、R1 回归失败。

### R2-06 端到端正常链 + 三语言（P0）

`text`：`R2-06 建立真实 PG、CordisSqlDriver、RuntimeWorker 与 G5 的端到端正常链 live gate，覆盖 C17/Rust/MoonBit 的 model→tool→model→terminal、连续工具调用、身份归因及默认路径兼容，交付逐行机器证据。`

- 写集：`v29/tests/harness_runtime_live_support.py`、`test_harness_runtime_live.py`
- E01–03 三语言 normal；E04 连续两个 tool effect；E05 确定性 failure；E06 已提交结果进 history；E07 max_steps 续跑；E08 opt-in 关闭零 Harness；E09 terminal 再 drive 无新增。
- 证据：每 tool T1 fresh=1、T2 commit=1、双侧 execute=1、receipt+1；attempt seq 1/2/3；Worker `driver.settle=0`；model 可用确定性 Fake 且标注；tool/PG/G5 不 fake。
- 停止：绕过 `drive()`、合成 claim、直写 authority、放宽 decoder、未锁定 guest、任一语言 BLOCKED。

### R2-07 并发/恢复/fail-closed 故障矩阵（P0）

`text`：`R2-07 完成 Worker 级重复、并发、ACK loss、crash、stale、unknown、ACL、连接失效与 V25 projection 隔离的真实 PG/G5 故障矩阵，证明零重复执行、零二次结算、可恢复停止及全局锁基线。`

- 写集：`harness_runtime_live_support.py`、`test_harness_runtime_faults_live.py`、`test_harness_runtime_recovery_live.py`
- F01–F18（重复/2-8 进程/双 Worker/T1-T2 ACK loss/prepared crash/execute 后 crash/re-claim/stale/C17 denied-trap-invalid/unknown/timeout 57014/缺 A5-P/stream 缺失/binding 漂移/non-IDLE/replay 不可验证/projection-only/多 run 锁基线）。
- 证据：Worker trail、attempt/fence、T1/T2 决策、执行与 commit 计数、DB 前后差异；F18 输出 p50/p95/throughput（不设未批准阈值）。
- 停止：任一重复执行/二次结算/伪造 unknown/忙循环/失效连接复用/projection 绕过/authority 漂移；实现缺陷拆 R2-FIX-*。

### R2-08 独立 review + 全量回归 + closeout（P0）

`text`：`R2-08 对最终候选 SHA 独立 review，复跑 R2 全矩阵、R1 核心16与stage13、G4/GC-08及迁移门禁，回写 conformance、偏差台账、部署前提和最终验收，满足授权后单里程碑提交推送。`

- 写集：`docs/reviews/v29-g5h-r2-review.md`、`v29-g5h-r2-closeout.md`、`v29-g5h-conformance-matrix.md`、`v29-g5h-deviation-ledger.md`、`v29-g5h-final-acceptance.md`、`v29/README.md`
- 验收：R2 全 gate + R1 核心16/stage13 + G4/GC-08 + 两轮 accept/probe/cleanup；review ACCEPT；逐命令 results.tsv、逐场景 evidence、候选 SHA、diff 写域核查；F4 按实际范围关闭；A5-P/canonical replay/全局锁/未做范围披露。
- 停止：任一 FAIL/BLOCKED、review 非 ACCEPT、证据 SHA 不符、越权写域、缺提交授权。

---

## 4. 先做 / 后做 / 不做

**先做：** R2-00 → {R2-01, R2-02, R2-03} → R2-04（共享文件串行）。  
**后做：** R2-05 → R2-06 → R2-07 → R2-08。  
**不做：** 默认激活/production rollout；真实外部 model provider；listener/observe/inverse/teardown；H4 异常 lane；G8-S §14；retention；全局锁优化；自动 retry/reclaim；改冻结 SQL/G2 settlement；第二结算权威；改变 claim-first；宣称 H1–H4 关闭。

---

## 5. R2 PASS 谓词

```
R2_PASS =
  AuthorityAndPathAuthorized
  ∧ R2_00..07_PASS
  ∧ StreamInitializedBeforeAdmission
  ∧ TrustedAttemptIdentity
  ∧ OptInOnly
  ∧ E01..E09_PASS
  ∧ F01..F18_PASS
  ∧ AtMostOnceExecutionPerAttempt
  ∧ SingleSettlementAuthority
  ∧ NoUnsafeFallback
  ∧ NoDiscardedConnectionReuse
  ∧ R1_18_of_18
  ∧ Core16Green ∧ Stage13Green
  ∧ G4Green ∧ GC08Green
  ∧ MigrationAcceptTwice
  ∧ IndependentReview_ACCEPT
  ∧ EvidenceAndDocsComplete
  ∧ FailCount=0 ∧ BlockedCount=0
```

`PASS ≠ production activation`；提交推送另记 delivery 状态。

---

## 6. Owner 待拍板

| ID | 事项 | 建议 |
|---|---|---|
| O1 | §13.4 路径授权 / D-G5H-06 | 批准 R2 精确 Create/Modify 写域，不推定全面解冻 |
| O2 | F4 writer 归属与迁移 | G8-S/run 生命周期负责，additive migration 22 / probe 23，以审计确认可用为准 |
| O3 | Driver 接线 | CordisSqlDriver opt-in 接缝；不把 M2-D 当现成 DriverPort |
| O4 | Worker 合同扩展 | 批准显式驱动决策字段与兼容性扩展；默认 G4 不变 |
| O5 | A5-P 与新增读取权限 | 批准 scratch 函数级 grant；正式部署独立审批，不合并角色/不扩大通用 DML |
| O6 | live 验收边界 | 允许确定性 model + 真实 PG/G5；接受 pinned host library provisioning，缺依赖记 BLOCKED |
| O7 | 恢复范围 | 允许权威停止、重新观察与既有 re-claim；本轮不实现自动恢复调度 |
| O8 | 交付方式 | 全绿且独立 ACCEPT 后单里程碑提交并推送 main；否则保留候选与证据 |
