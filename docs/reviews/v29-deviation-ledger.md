# V29 G8-F Deviation Ledger（F0 / F1a / F1b / F2a / F2b / F3）

- 日期：2026-12-31
- 候选：**`33c58e1d`（`CC-G8F-002-01` 之后）；历史候选 `997fb071` 的 `not_qualified` 保留在 §3/§6、不改判**
- 状态：G8-F 参考冻结的偏差台账。只记录本轨的偏差、环境前置、residual 与 `not_run`；不改变 G8-S/G9/G10 的分母。
- 对应矩阵：[v29-conformance-matrix.md](v29-conformance-matrix.md)；独立复核：[v29-final-review.md](v29-final-review.md)。
- 上游台账：[G8-S deviation ledger](v29-g8s-deviation-ledger.md)（pre-existing 段输入，不改其条目）。

---

## 1. 偏差与裁决

| ID | 类别 | 内容 | 处置 | 状态 |
|---|---|---|---|---|
| `D-G8F-PLAN-001` | doc / baseline | 计划 §0/§1.2 的基线（`HEAD=9aaa0acb`、`max=31/probe=32`、Q1/Q3/Q4/Q6“未裁决”、S-1…S-7“全部未交付”）在开工时已全部过期 | F0 只读重读并回写计划 §1.6.1–§1.6.6（S-1…S-7 全 delivered；Q1=step32 trigger、Q3=无 terminal 旁路、Q4=cold-copy 可得/PITR 不可得、Q6 噪声 10.1%；max=33/probe=34）；未沿用旧值 | closed |
| `D-G8F-ENV-001` | environment | 2026-12-31 旧 scratch 清理删除了三个 gate 依赖的预构建工件：`g5-spikes/dig-surface/corpus/**`、`g5-resolver-pin/gate-build/.../v29-dig-surface-resolver`、`h5-moonbit/toolchain/moon-home/**` | 从同仓 sibling worktree 恢复，并按 manifest/pin 校验：`v29_core_impl_b.embedded.wasm=e70f6a8b…`、`v29_core_impl_b.wasm=24daf9b2…`、resolver `b9cb58e0…`/2627568 B、`bin/moon=b9c71aba…`、`bin/moonc=153a10bf…`；全部落在 gitignored scratch，**不改仓库跟踪文件**。只证明工件身份，不证明离线可重建性 | closed |
| `D-G8F-ENV-002` | environment | `v29/.scratch/pg` 有 4 个旧 scratch 目录（其中 3 个 postmaster 仍在运行），由并行迭代遗留，其迁移链停在 step 12/14 | **未清理**（避免误删他人证据）；两轮 gate 使用各自唯一 run-id 的新集群，不受影响。仅记录 | closed（disclosed） |
| `D-G8F-RUN-001` | test hygiene | `test_native_service_live.py` 在**并行**执行时曾一次假失败（`N3: no tool effect succeeded after revoke`），单跑 118 cases 绿（`CC-G8F-002-01` 后为 125） | 两轮 clean 全部**串行**执行；该事实保留在 F0 证据与矩阵 §2 | closed |
| `D-G8F-RUN-002` | environment | `test_harness_dispatch_live.py` 首轮 `exit=2`（`moonbit-normal:toolchain_drift`，moon/moonc 观测为 `None`，因为 `DEFAULT_MOON_HOME` 指向被删 scratch） | 恢复 moon-home 后 `pass=18 fail=0 blocked=0`、exit 0；判定为 environmental，不是代码回归 | closed |
| `D-G8F-SEC-002` | scope | 计划要求的“admission 通过后替换目标 → 使用点 fail-closed”在 Python 侧无观测面：`v29_process_admit` 只导出一次性 `admit()`（无 open/inode），`open_admitted` 全仓无调用者，真实启动路径 `admit_launch_path`（`v29/exec/native/src/process_executor.rs:189-193`）的 dev/ino 比对无 Python 绑定；dev/ino 本身也不能检测同 inode 内容改写 | 整行 `NOT_RUN: use_point_not_observable`、`cases=0`；per-call 重新判定 4 条断言作为**补充证据**执行但不计 cases、不计 PASS。Oracle 裁决导出 `prompt-exports/oracle-chat-2026-12-31-164639-untitled-chat-f118b3-6d71.md` / sha256 `799e3781985aae7b8c7083ca5634ae5307981d5cca87e4560410e75ae3454e2f` | residual（已披露，非 blocker） |
| `D-G8F-SEC-003` | doc / impl mismatch | 计划 §5.3 写“非 0700 目录、非 0600 脚本、可执行位异常 → 拒绝”，冻结实现的实际规则是 **owner 匹配 + 无 group/world 写（`mode & 0o022`）**：`0o750/0o755` 根与 `0o640/0o644/0o755` 脚本均被接受 | `test_security_matrix.py` 记录实测语义（`F2-SEC-003` 的 `mode_bits`/`deviation` 字段），不按计划措辞伪造拒绝；native artifact / launch 半边**拆成独立行** `F2-SEC-003N`（`not_run: launch_admission_not_exposed_to_python`、`cases=0`），不再包在 PASS 行内（复核 blocker 4 的修正） | closed（文档修正 + 行拆分） |
| `D-G8F-OBS-001` | doc / impl mismatch | 计划 §1.4/§4.1 暗示 `CordisSqlDriver(observer=…)` 构造时强制校验身份。实测：`CordisSqlDriver.__init__` 只做 `self.observer = observer or connection`（`v29/runtime/cordis_sql_driver.py:54-63`）；强制校验在 `SqlCordisDriverPort.__init__`（`:1007-1027` → `_verify_driver_identity` `:717`） | F1b 按事实实现：port 构造被拒（`authority_unavailable`），plain driver 构造成功但写操作被 ACL 以 42501 拒绝；矩阵/教程措辞已按实测修正 | closed |
| `D-G8F-OBS-002` | production limitation | `verify_query_observer` 只接受**精确** `g2`/`g4` 链（`v29/cordis/sql_query_port.py:97-100` 的 `OBSERVER_PROFILE_CHAINS`，`tuple(observed) == expected`）。因此 `g4v2`/`g4r`/`g5…` 上 dispose/lifecycle 的只读 observer 无法构造 | F1b 用第二个精确 `g4` 集群完成真实构造对照，并把 g4v2 被拒作为一条通过断言显式记录。按计划 F1b 停止条件不属于“observer 可写/拿不到独立只读连接”，故不记 blocker；作为 residual 保留 | residual（已披露） |
| `D-G8F-CRASH-001` | scope | 计划 §4.4 首选新增 `v29/tests/fault_child.py`，但 §13.4 G8 的硬 Create 清单只列 4 个测试文件，未授权该文件 | 按 Oracle 裁决与退回方案：崩溃子进程**内联**为模块级 `multiprocessing.Process`（`test_crash_matrix.py`），零新增文件；deviation ledger 不自行授权突破硬清单 | closed |
| `D-G8F-EVID-001` | evidence | `prompt-exports/` 下有 644 个历史文件为 `0644`（早于本轨，属其它里程碑） | 本轨只对**自己的**证据（`prompt-exports/f0-gates/**`、`oracle-chat-2026-12-31-*.md`）断言 0600；历史文件仅计数、不改权限、不删除。`F2-CRED-001` 记录 `pre_existing_loose_files` | closed（disclosed） |
| `D-G8F-EVID-002` | evidence / dead counter | `NativeGatewayStats.resends` 只有声明与读取（`v29/runtime/native_tool_gateway.py:181`、`:678`），**无自增点**（pre-existing；A3 复核 B1 同类）。F1a 早期把 `resends=0`/`driver_settle_calls=0` 写成字面值 | 已给每个字面字段加 `*_source` 出处；`F1-CR-002` 的 `provider_sends=1` 改名为 **`provider_send_facts=1`**（持久 V25 unknown 事实，不是 gateway 计数），并同时记录 `gateway_sends_in_window=0`；`F1-CR-008` 去掉无意义的 `post_terminal_appends`、改记 `terminal=False`。F1a 的**判据**只用真实计数器（gateway `sends`、`attempts`、`settle_receipts`、`entries`、`requests`）；dead counter **不作为**任何判据 | closed（复核 blocker 3 / major 1 的修正） |
| `D-G8F-RESTORE-001` | production limitation | `v29_exec.restore_epoch_record_check(bytea)` 只校验 `check_name` 闭集并返回 `{recorded:true}`，函数体**不写** `restore_epoch_checks`（`v29/exec/schema_v2.sql:496-524`，step 8） | 生产侧没有持久 restore epoch 记录；F2b 的五项对账/`dispatch_open` 是 **gate 内状态机**（任务允许），文档与矩阵均不宣称生产恢复记录已持久化；runbook 明写“不得把 `{recorded:true}` 当对账证据” | residual（pre-existing） |
| `D-G8F-RESTORE-002` | scope | RR-002 使用**同点** cold-copy（`ColdCopyRestore.drill()`），不是更旧 PG 时间点/PITR；同点恢复本就不缺行，矩阵原先把 `missing effect rows=0` 当作“缺行不判 not-sent”的证据是**过度声明** | 承接 `D-G8S-RESTORE-002`：RR-002 记为 **PASS (scoped)**，向量内新增 `scope=same_point_cold_copy`、`older_point_restore=not_run: pitr_unavailable`、`missing_row_scenario=not_run: no_missing_row_constructed`；“不判 not-sent”只由真实 boundary 行分类（`same_generation_retryable`/`unknown_quarantine`）+ `not_sent_claims=0` 支撑（复核 blocker 5 的修正） | residual（minor，已重新 scope） |
| `D-G8F-RESTORE-003` | scope | RR-004 删除的是 **stream R2 文本 chunk**，不是计划要求的“CAS 外部响应字节”；quarantine debt 由 drill operator 直接 `INSERT`（step 20 只有 cleanup-debt seam） | RR-004 记为 **PASS (scoped)**，向量内新增 `cas_surface`、`external_response_cas=not_run: external_response_cas_not_exercised`、`debt_source=restore-drill operator INSERT`；矩阵不再写“真实 open debt”（复核 blocker 6 的修正） | residual（minor，已重新 scope） |
| `D-G8F-RES-001` | scope | `F2-RES-005` 只覆盖 `max_steps`；计划要求的 tokens/wall-clock 两级预算在本 profile 不存在，且 worker 耗尽预算时不写 `stop_recovery` 标记 | 拆成 `F2-RES-005`（PASS，steps 级 + 非终态断言）、`F2-RES-005T`（`not_run: token_and_wall_clock_budget_absent`）、`F2-RES-005R`（`not_run: loop_budget_stop_recovery_not_emitted`）；不把 steps 级当 run 级全量（复核 major 2 的修正） | residual（已重新 scope） |
| `D-G8F-CAS-001` | consistency | 截断 R2 chunk 在 store 层先抛 `PayloadIntegrityError`（长度/digest 校验），reader 记为 `payload_unavailable` | 与 `D-G8S-RESTORE-001` 一致；F2a `F2-RES-007` 接受 `PayloadUnavailable|PayloadIntegrityError` 并记录实际 reason；F2b `RR-003` 接受两个 stop reason | closed |
| `D-G8F-F1B-001` | evidence strength | `F1-OBS-004` 的计数是“非零 baseline（start=1、attempts=1）+ 重连窗口 delta=0”，而 `sends`/`settle_receipts` 在无 V25 seed 的 fixture 中是 `0→0`（弱证据） | 显式披露；用一次真实写入使 `start_calls+1` 证明计数器是活的；`sends`/`settle_receipts` 的强证据由 `F1-ACK-001`（`settle_receipts_delta=0`）与 `F1-CR-002`（`settle_receipts`=1）承担 | closed（disclosed） |
| `D-G8F-DOC-001` | doc | 教程初稿写“B3-M 未实现”，与交付台账（B3-M-1/2/3 + `test_owner_model_action.py` 152）冲突；`v29-g8-g10-common-contract.md:26/:30` 同段文字亦过期 | 教程改为“B3-M 已交付；`model-aware recovery promotion` 仍 not_run”，并标注 common contract 该句过期；不改设计文档正文（不在 G8-F 写集） | closed |
| `D-G8F-REVIEW-001` | review | 独立只读复核（HEAD `dd04eac5`）给出 `verdict: red`：6 blocker / 3 major / 5 minor，集中在两轮未完成、`final-review` 缺失、字面计数器、`not_run` 计入 PASS、RR-002/RR-004 场景替换、CRED 证据范围 | 逐条处置：两轮 clean 重跑（本台账 §3）；`v29-final-review.md` 交付；`provider_sends`→`provider_send_facts`；`F2-SEC-003N` 拆分；RR-002/RR-004 重新 scope + not_run；CRED 证据集合扩到 `g8f-round*` 并 chmod 0600；observer gate 增加逐向量 JSON。复核结论与处置记录在 `v29-final-review.md` | closed（见 §6） |
| `D-G8F-CRED-001` | evidence / blocker | `F2-CRED-001` 要求本轨原始证据 0600，但 round runner 用 shell 重定向生成的 `prompt-exports/g8f-round{1,2}.out` 为 `0644`，导致两轮 clean 中该 gate 失败 | runner 改为 `umask 077` 启动，文件创建即 0600；旧证据归档为 `g8f-round{1,2}-invalid-credperms.out`（不删除、不改写、不计入）；gate 的本轨证据集合含 `f0-gates/**`、`oracle-chat-2026-12-31-*`、`g8f-round*` | closed（blocker `B-G8F-001`） |
| `D-G8F-LATE-001` | pre-existing gate / blocker | 既有 reuse gate `test_native_service_live.py` 的 `check_cached_response_after_revoke` 间歇失败：单跑 3 次 1 绿 2 红，两轮各红一次。根因已定位：该用例的 model handler 首次返回**两个** tool_calls（`test_native_service_live.py:291-307`），hook 只暂停第一个 child frame；测试 revoke 该 binding 后释放，settle guard 正确拒绝被撤销 target（其 effect 保持 `claimed`、`gateway.stats.settle_committed=0`），随后循环继续派发第二个 tool call 并合法成功 → 断言 `all(tool_call != 'succeeded')` 把“另一个 effect 成功”误判为“撤销后的响应成功” | **调查（RepoPrompt Investigate，session 1145B97C，只读）**：单跑 9 次 4 绿 5 红（56% 失败），另 16 个 in-process world 10 绿 6 红，合计 25 次 14 绿 11 红（44%）；100% 相关：首个被 claim 的 tool 是 `repo_read_file` → 8/8 绿，是 `repo_get_code_structure` → 6/6 红。根因：每个 run 有两条 native generation（`native_tool_gateway.py:249-255`/`:365`），两条 tool effect 同事务插入、`created_at` 完全相同（`schema_v1.sql:526`），claim 顺序由 sha256 派生的 `effect_id` 决定（`schema_v2.sql:2494-2499`）→ 每 run 约 50/50 的「hash 硬币」；hook 暂停的是最先返回的响应（`test_native_service_live.py:574-581`、`native/executor.py:346-347`），而 revoke 目标硬编码为 READ_FILE（`:601-605`）→ 被暂停的 sibling 从未被撤销、合法 settle；随后 worker 才 claim READ_FILE，在 `native_effect_bind` 就被拒（`native_tool_gateway.py:380-388`），**frozen settle guard 根本没被触达**。契约允许同 run 不同 effect 独立执行/结算（common contract `:18`/`:13`）；25/25 run 的产品谓词「撤销后的缓存响应不得结算」成立。抓到的失败行：succeeded `effect_id=9a4d9804-1f00-fc8c-96c8-442fa78aba10`（attempt=1/fence=1/claim_owner=NULL/settled=true）与 claimed `effect_id=f25dde43-b4dd-bf50-edff-56e43c7c0315`（claim_owner 非空）是**两个不同 effect**。窄不变量（被撤销响应不得结算）成立，但 required gate 两轮非 0；按 Oracle 裁决，未经明确授权不修改既有 gate → `F1-LATE-001` 记 **reuse (narrow, not PASS)**，F3 `not_qualified` | **CLOSED_VERIFIED**（`CC-G8F-002-01` 实施 + 50/50 验证 + 新候选 `33c58e1d` 两轮 37/37 clean） |
| `CC-G8F-002-01` | change-control（approved / implemented / verified） | `B-G8F-002` 的 test-only gate correction，采用 Oracle 裁决的 **F2+F1**：hook 发布 paused slot/binding/generation，revoke 目标 = 实际暂停的 generation；断言收窄到目标 effect 的 frozen identity；记录 `_settle` 逐次尝试以区分 settle-guard 与 bind-stage；保留两个 tool_calls、两条 generation、hook 位置、revoke→release 顺序与安全谓词 | **authorization approved**（用户 2026-12-31 明示授权，文本入档）。基线 `edf0f51b`；范围仅 `v29/tests/test_native_service_live.py`；pre sha256 `f99e39b208efe4a48aa2c216704357c10f18a436353f6de2e287c476c73a7c8c` / 43086 B，post sha256 `7c88afdba04b9360ab80b57768f5c017b1d557533785998742ff897dd4d98b99`，patch sha256 `e31bb416542964701926c2dc796ab6a8cf5bbcc15d075a938a64e68667ec7deb`（168 行，+88/−17）。未改产品/共享调度/schema/其他 gate；安全谓词「撤销后的缓存响应不得结算」未弱化。50 次重复验证见 `E-G8F-002-REP` | `CLOSED_VERIFIED` |
| `E-G8F-002-REP` | evidence | 50 次独立运行（`prompt-exports/g8f-cc50-50.json`，0600）：**50/50 exit 0**；`guard_reached=50`、`target_settle_refused=50`、`target_settle_committed=0`、`target_succeeded=0`、`target_outcome_digest_present=0`、`slot_mismatch=0`、`settle_committed_global=0`；首暂停 slot 分布 read_file=26 / get_code_structure=24（均 ≥10）；耗时 749 s | closed（验证通过；新候选两轮 clean 已通过；元数据 `prompt-exports/g8f-cc50-meta.json`） |
| `D-G8F-ROUND-001` | evidence | 两轮 clean 之后才写本文书/矩阵的“两轮结果”一栏，因此最终 F3 提交是 doc-only closeout | 两轮的 `candidate_sha` 记录为 **closeout 前 HEAD**，`dirty_tree_digest` 记录为两轮实际工作树摘要；closeout 提交只改文档（`git diff --name-only` 只含 docs），不改测试/代码；矩阵与本节显式披露该顺序 | closed（disclosed） |

---

## 2. 环境前置（env_restore，非仓库改动）

| 工件 | 恢复来源 | 校验值 | 用途 |
|---|---|---|---|
| `v29/.scratch/g5-spikes/dig-surface/**` | sibling worktree `rp-agent-dabb46de-agent`（同仓，非本任务分支） | `v29_core_impl_b.embedded.wasm`=`e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc`（=`test_g5_resolver_pin.PINNED_SAMPLE_ARTIFACT`）；`v29_core_impl_b.wasm`=`24daf9b2284dd2c1bd3eeae6a83ca45ca2be692ebef9600e01ebbfc909e7eb57`；1.3 MB | F2-RES-003/004、`test_harness_dispatch_live`、trust-chain fixtures |
| `v29/.scratch/g5-resolver-pin/gate-build/target/release/v29-dig-surface-resolver` | 同上 | sha256 `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507` / 2627568 B（= `resolver_manifest.json`） | budget / firewall / trust-chain / dispatch |
| `v29/.scratch/h5-moonbit/toolchain/moon-home/**` | 同上 | `bin/moon`=`b9c71aba…`、`bin/moonc`=`153a10bf…`（= `v29/tests/fixtures/harness_dispatch/manifest.json` 的 `toolchain.locked`）；374 MB | `test_harness_dispatch_live` 的 `moonbit-normal` lane |

**边界声明**：三项均在 gitignored scratch；未修改任何仓库跟踪文件；未从网络下载；恢复只证明**工件身份**与 manifest 一致，不证明离线可重建性。Oracle 裁决（sha256 `799e3781…`）认可该处置，但要求 required gate 仍须实际 `exit 0`。

---

## 3. 两轮 clean（同一候选）

**当前候选**：`33c58e1de957787eb2a9d1edb26653d8d05ec0c6`（`CC-G8F-002-01` 之后）。

| 轮 | candidate_sha | dirty_tree_digest | gate 数 | 全绿 | 失败 gate | 证据 |
|---|---|---|---:|---:|---|---|
| 1 | `33c58e1de957787eb2a9d1edb26653d8d05ec0c6` | `d802acdc064773cb5d36cf7cc512d34a879c4643dc28d5d4953fcf915912753d` | 37 | 37 | — | `prompt-exports/g8f-round1.json`（0600） |
| 2 | `33c58e1de957787eb2a9d1edb26653d8d05ec0c6` | `d802acdc064773cb5d36cf7cc512d34a879c4643dc28d5d4953fcf915912753d` | 37 | 37 | — | `prompt-exports/g8f-round2.json`（0600） |

**判据结果：成立**（37/37，两轮同 cand/digest，probe 34）。历史候选 `997fb071` 的 36/37 记录与失败证据保留，不改判（见 `D-G8F-LATE-001`）。

## 4. Residual / not_run（G8-F 收口时的合法项）

| 项 | 状态 | 依据 |
|---|---|---|
| 使用点替换窗口（TOCTOU） | `not_run: use_point_not_observable` | `D-G8F-SEC-002`；Oracle `799e3781…` |
| PITR / 生产恢复点 | `not_run: pitr_unavailable` | `D-G8F-RESTORE-002`；`ScratchCluster` 无 basebackup/archive |
| restore epoch 生产持久化 | residual（pre-existing） | `D-G8F-RESTORE-001`；step 8 函数不写表 |
| dispose/lifecycle observer 仅 g2/g4 | residual | `D-G8F-OBS-002`；`sql_query_port.py:97-100` |
| `NativeGatewayStats.resends` 无自增点 | pre-existing dead counter，不作判据 | `D-G8F-EVID-002` |
| 真实删除 / R4 reclamation | `not_run: deletion_disabled_by_design` | `retention.py:40`、`:127` |
| 通用 durable execution 增强（A1/A2/A4/A6） | `deferred_by_roadmap_s5` | 路线图 §5 |
| patch marker / app_version / 跨版本恢复（A3/A4） | `deferred_by_roadmap_s5` | 同上 |
| 自动接管 / recovery budget | `deferred_by_roadmap_s5` | 同上 |
| 签名 / notarisation / sandbox / cross-UID / network deny / preemptive deadline | `out_of_n2_scope` | A3 复核 §6 |
| 多租户敌对代码 | `not_in_scope` | 主设计 §15 |
| G9 / G10 正式 Gate / 生产启用 | `not_in_scope` | G8 台账 §5 |
| `model-aware recovery promotion` | `not_implemented` | G8 台账 §1 |
| `v29_exec` owner 控制字符准入 | `pre_existing_domain_residual` | G8 台账 §1 |
| 跨进程 wake | `out_of_scope_single_process` | 共同合同 §2 |
| 真实 provider 网络 / A3 重跑 | `not_run` | G8-F 全离线；A3 已在 `9aaa0acb` 单独 PASS |

---

## 5. 继承的 G8-S residual（不改号、不改写）

| G8-S 项 | 继承方式 |
|---|---|
| `D-G8S-RESTORE-002`（RR-002 同点 cold-copy，非 PITR） | 由 `D-G8F-RESTORE-002` 承接；矩阵 §9 引用行保持 `G8S-RR-002 PASS (scoped)` |
| `D-G8S-RESTORE-001`（截断经 store 报 `payload_unavailable`） | 由 `D-G8F-CAS-001` 承接；F2a/F2b 均接受两 reason |
| 真实 provider/A3 未在 G8-S gate 重跑 | 原样保留 `not_run` |
| 真实删除 / R4、PITR、`model-aware recovery promotion`、`v29_exec` 控制字符 | 原样保留 |

---

## 6. 判定

- **当前候选 `33c58e1d`：G8-F PASS（reference freeze）**。`CC-G8F-002-01`（F2+F1，单文件）闭合 `B-G8F-002`：安全谓词未弱化，50 次独立验证 50/50（`guard_reached=50`、`target_settle_committed=0`、`slot_mismatch=0`），新候选两轮 37/37 clean（§3）。
- **历史判定保留**：候选 `997fb071`（及 `edf0f51b`）的 `not_qualified` 与 `B-G8F-002` 失败证据仍然有效，不追溯改判；`F1-LATE-001` 在当时不判 PASS，在本候选按 PASS 记（matrix §5 两行并列）。
- `B-G8F-001`（本轨证据权限）已闭合；`B-G8F-002` 状态 `CLOSED_VERIFIED`。
- `NOT_RUN` 子项共四条：`F2-SEC-002`、`F2-SEC-003N`、`F2-RES-005T`、`F2-RES-005R`（均 `cases=0`）；另有 RR-002/RR-004 的 scoped 半边与 PITR 等范围性声明。全部不计 PASS、不计 cases。
- 残余强度说明：`test_native_service_live.py` 内的 run-wide `settle_committed == 0` 依赖 worker 在 `stop_recovery` 后不再派发 sibling；与 sibling 无关的判据是目标级 `target_settle_committed == 0` 与目标 `_settle` 尝试全拒，二者同时存在（复核 minor 6）。
- G8-F 不改 G8-S 的 35 行 verdict，不覆盖 G9/G10 或生产启用。
