# V29 G2 A2 · M8-C Successor-Creation Matrix 交付记录（2026-12-28）

**结论：`G2-PARK-SUCCESSOR-CREATION` 的七格 M8-C 实跑矩阵全绿（7/7，exit 0），但本文件不是 integrated G2 闭合，也不改写任何历史分母。** 本轮只交付一个未提交的独立测试脚本加本记录。基线 `main@5fd13885defa162725f06c2e1886dae2591e70c9`；工作树 `rp/agent/a2-g2-m8c-successor`，HEAD 与基线一致。

任务来源：`docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md` §2 A2、§5；`docs/reviews/v29-pre-g7-debt-audit-2026-12-28.md` 六个 park 台账 `SUCCESSOR-CREATION` 行与 G2-integrated 专项；`docs/plans/v29-g2-m8-successor-ready-deep-plan-2026-12-25.md` §1.2、§7（32+7 分账）；`docs/plans/v29-g2-closure-deep-plan-2026-12-25.md` §6（M8 六 park 处置）。

## 1. 交付物与工作区状态

| 项 | 路径 | 状态 |
|---|---|---|
| M8-C 矩阵脚本（新） | `v29/tests/a2_m8c_successor_matrix.py` | 未提交（untracked），1923 行（`wc -l`），sha256 `1d4db9db4801bc2d169c85d04b7b0bd5386c2849f98ed386d7b7be7a38f40baf` |
| 本记录（新） | `docs/reviews/v29-a2-g2-m8c-successor-matrix-delivery-2026-12-28.md` | 未提交（untracked） |

`git status --short` 在最终实测后仅列出上述两项；`git diff --check` 无输出。本记录自身的 sha256 不写入正文（自引用会改变被记录的字节），由交付回报给出。未改动 `v29/migrations.py`、任何 registrar、registry 测试、`v29/runtime/**`、`v29/README.md`、`v29/tests/test_g2_successor_ready.py` 或任何既有 gate；未 stage、未 commit、未 push；未回写 G2 matrix/ledger/README；未修改 `test_g2_successor_ready.py` 的任何字节，也未改写 M8-R 的 32 格结论或四个 deferred park 的分母。无真实 provider、无网络套接字；数据库只用 `v29.migrations.ScratchCluster.create(uuid, "a2-m8c-fresh")` 的 disposable 本地 PostgreSQL 18.4。

脚本只 import 共享 fixture 库 `v29/tests/cordis_b5_fixture.py` 与 v29 运行时模块（`v29.contracts.envelope`、`v29.runtime.barrier/gateway/session/worker`、`v29.migrations`）。它不 import `test_g2_successor_ready.py`，也不 import 任何 `prompt-exports/**` 历史 handoff，因此 A2 结果不依赖 A1 文件内部结构。

## 2. 环境、实际 argv 与退出码

全部命令在仓库根串行执行，Python 固定为主工作区解释器（工作树内无 `../pgembed`，故不用 `uv run --frozen`）：

| # | 实际 argv | 退出码 | 终端输出 |
|---|---|---|---|
| 1 | `/Users/wxl/Projects/pg-agent/.venv/bin/python -m py_compile v29/tests/a2_m8c_successor_matrix.py` | 0 | 无业务 marker |
| 2 | `/Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/a2_m8c_successor_matrix.py` | 0 | `[passed] g2-m8c-successor-creation; live=no; lanes=0; cleanup=not_applicable` |
| 3 | `/Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/a2_m8c_successor_matrix.py --lanes` | 0 | 7 行 `lane<TAB>proofs<TAB>edge`（静态合同，无 DB） |
| 4 | `/Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/a2_m8c_successor_matrix.py --live` | 0 | `[passed] g2-m8c-successor-creation; live=yes; lanes=7; cleanup=pass` |

第 4 项本次实测耗时 7–10 s（含 cluster 创建与销毁）。同一 argv 在本次会话连续执行多次均为 exit 0、`checks=868`、`lanes=7`、`cleanup=pass`，计数不随 UUID 漂移。

**回归抽查（同候选，只读不动既有 gate）。** `v29/tests/test_terminal_barrier.py` static exit 0（`cases=9`）、`--live` exit 0（`cases=43; live=true`）；`v29/tests/test_g2_successor_ready.py` static exit 0（`[passed] g2-successor-ready; live=no; lanes=0; cleanup=not_applicable`）、`--live` exit 0（`[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass`）。即新增文件未改变 M8-R 与 G4 barrier 的既有结果；A2 未修改这两个脚本的任何字节。

**profile 与实际链。** 唯一 cluster `a2-m8c-fresh` 用 `migrations._load_step_registry(profile="g4r")` 从空库 fresh 安装，实际 applied = `1,2,3,4,5,7,8,9,10,11,12,13`（等于 `G4R_REQUIRED_VERSIONS`），再次应用返回 `[]`（no-op 幂等）。未跑 g4v2→g4r 升级路径——那属于 A1/M8-R 的 cluster A 口径，A2 不重复。

**cleanup。** `clusters_created=1`、`clusters_destroyed=1`；`cleanup_proof` 五项 `pg_ctl_returncode=0`、`postmaster_pid_absent=true`、`root_removed=true`、`socket_removed=true`、`destroyed=true` 全真（脚本 `ScratchRegistry.all_ok()` 要求恰一个名为 `a2-m8c-fresh` 的 cluster 且证明完整，否则输出 `[incomplete]` 并 exit 1）。`v29/.scratch/pg/` 运行后为空目录。

## 3. 七格逐格结果

参与方一律使用**与 `session_start` 相同的 runtime LOGIN**（`session_bindings`/`requests` 以 `(principal, session_id)` 为键，principal 是 `session_user`），各自独立 backend PID、独立显式 `READ COMMITTED` 事务，`lock_timeout=20s`、`statement_timeout=30s`。旁观者是独立 bootstrap `READ ONLY` 连接，不取业务锁，做 18 表全列（含 `row_xmin`）有序快照。每格都先经真实 `SessionAPI.start → RuntimeWorker`（fake model/tool）把 run 推到 `terminal_success`，再按格需要发布 barrier 前缀。

| # | lane（原始 ID） | 并发结构（先手 → 后手） | 实测等待边 | 胜方/结果 | 败方结果 | 断言数 |
|---|---|---|---|---|---|---|
| 1 | `dual_steer.same_key_same_bytes` | A=steer(key K, 字节 B) 持事务 → B=steer(K, B) | `wait_event=Lock`、`pg_blocking_pids=[A]`、未授予锁 `locktype=advisory` | A `committed`，唯一 successor，`binding_generation+1` | B `replay`，响应 = A 响应仅 `disposition` 改 `replay`，同 `run_id`/同 generation，18 表零差分 | 104 |
| 2 | `dual_steer.same_key_different_bytes` | A=steer(K, B1) → B=steer(K, B2) | 同上（advisory） | A `committed`，唯一 successor | B `conflict` / `request_conflict` / `retryable=false`，零差分；争议 key 只有 1 条 receipt | 104 |
| 3 | `dual_steer.different_keys` | A=steer(K1) → B=steer(K2)，两者 expected 均指向旧 run | 同上（advisory） | A `committed`，唯一 successor；binding 指向它 | B `stale` / `stale_generation` / `retryable=true`，零差分，且未写 K2 的 receipt | 103 |
| 4 | `steer_order.steer_before_barrier` | A=steer 先取 run 行锁 → B=`barrier_stage(ready_for_successor)` | `wait_event=Lock`、`pg_blocking_pids=[A]`、未授予锁 `locktype=transactionid`（B 已持 `v29_cordis.runs` 行锁） | A 拒绝后 rollback，B 提交唯一 ready witness；显式重试 steer `committed` → 唯一 successor | A 两次拒绝：`stale/teardown_pending`（未发布 publish，`terminal_digest IS NULL`）、`stale/teardown_uncertain`（已发布 digest、ready 缺失），两次均 18 表零差分 | 119 |
| 5 | `steer_order.barrier_before_steer` | A=`barrier_stage(ready_for_successor)` 取 run 行锁 → B=steer | 同上（transactionid / `v29_cordis.runs`） | A 提交 ready（B 未提交时 ready 对旁观者不可见）；B 在 A 提交后提交 `committed`，唯一 successor | B 提交前 successor run 对旁观者不可见（B 的写与 A 的 ready 不混同）；B 提交后 binding/receipt/successor 三者一致，且此后再无额外写（`s1 == s2`） | 113 |
| 6 | `steer_order.steer_before_resolve` | A=operator `debt_resolve` 未提交 → B=steer 与之重叠 | 无共享锁（见 §7），以重叠事务 + 可见性为证：两 backend 均在事务内，A 的 resolution 对任何其他会话不可见 | A 提交 resolution；barrier 发布 ready 并冻结 `debt_ids=[d]`；重试 steer `committed` → 唯一 successor，唯一 resolution | B `stale/teardown_uncertain`，18 表零差分，未发布 ready | 110 |
| 7 | `steer_order.resolve_before_steer` | A=operator resolve 未提交期间 B=steer 重叠；A 提交后 B 再次 steer | 同上（overlap） | A 提交后 debt 已 `resolved`；barrier 发布 ready 冻结 `[d]`；重试 steer `committed` → 唯一 successor | 两次 steer 拒绝均 `stale/teardown_uncertain`、零差分——**只解决债务不发布 ready 时仍拒绝**，说明前置是 ready witness 而非 debt 状态 | 113 |

子测（不计入七格分母）：`atomicity_subtest`，97 条断言。

## 4. 四条必证命题的证据落点

| 命题 | 落点 |
|---|---|
| **唯一 successor** | 每格 `run_count(observer) == before + 1`；`assert_successor_committed` 内校验 `run_id == run_id_for(effect_id_for(principal, key, 'session_steer'))`（确定性身份，Python 独立复算）、`requests` 恰 1 条 `verb=steer` 且 `disposition=committed`、successor 恰 1 条 `model_call/ready`、successor 尚无 barrier。lane 1/2/3 另证败方未增加 run。 |
| **generation 原子更新** | 每格 `binding_generation == before + 1`、`current_run_id == successor`、`current_run_request_key == 获胜 key` 三者同时成立。`atomicity_subtest` 给出全或无证明：同一 steer 在显式事务内可见 run/binding/receipt 三处写入，旁观者全部不可见；`ROLLBACK` 后 18 表快照与调用前完全相等（无孤儿 run、binding 未动）；同参重试以**同一确定性 run id** 成功，且 `s0→s1` 差分表恰为 `{runs, pins, effects, requests, session_bindings}`。 |
| **败方零已提交写入** | lane 1/2/3 在败方提交后取 S2 与胜方提交后的 S1 做**整份 18 表（含 `row_xmin`）相等**断言，证明败方无已提交写入；lane 2 另证争议 key 只有 1 条 receipt、lane 3 另证未写败方 key 的 receipt。lane 4/6/7 在拒绝后先 `ROLLBACK` 再取观察快照，证明无已提交写入，**不声称事务内从未产生临时写入**。 |
| **未 ready 拒绝** | lane 4 覆盖 ready 缺失的两种形态：`terminal_digest IS NULL` → `stale/teardown_pending`；digest 已发布但 ready 缺失 → `stale/teardown_uncertain`，均 `retryable=true`、零写、不发布 ready、不产生 successor。lane 6/7 证明只有 ready witness 才算前置（仅 resolved debt 不足以放行）。lane 5 的 pre-check 也复用同一拒绝。 |

`LANE_PROOFS` 在脚本内静态固定每格直接断言的命题集合，并静态强制：每格 ≥2 条、集合闭合于四码、四码并集完整。

## 5. 断言计数与 marker

- 静态：`static_cases=56`，唯一末行 `[passed] g2-m8c-successor-creation; live=no; lanes=0; cleanup=not_applicable`。
- live：`checks=868`（子测 97 + 七格 104/104/103/119/113/110/113；其余为 cluster 初始化、g4r 安装与 `cluster_starts_empty` 等）。逐格 marker `[lane] <原始 ID> pass` 恰 7 条且顺序固定为设计顺序，唯一末行 `[passed] g2-m8c-successor-creation; live=yes; lanes=7; cleanup=pass`。
- 静态合同（无 DB，56 例）核对：7 个 ID 与 `docs/designs/v29-g2-successor-ready-v1.md` §7 的 fenced 块逐字一致、3+4 分区、命名空间与 M8-R 的 `ready.*`/`debt_barrier.*` 不相交、`7×4+4+3+4=39` 与 `7×4+4=32` 分账、steer payload 键集与 `v29/runtime/schema_v1.sql` 中 `session_steer` 的 `exact_keys(payload, ARRAY[...])` 实读一致、steer body 含 `ready_for_successor`/`teardown_pending`/`teardown_uncertain`/`g4_run_create`/binding 更新语句、canonical 往返与确定性身份、`g4r` ⊇ `g4v2 ∪ {13}`。

## 6. 适用范围与明确不覆盖

**覆盖**：`G2-PARK-SUCCESSOR-CREATION` 的 7 格（3 dual-steer + 4 steer/barrier/resolve 双顺序），在 fresh `g4r` 链上、经真实生产入口（`session_start`、frozen `advance`、`barrier_stage`、`g4_report_execution_debt`、`debt_resolve`、`session_steer` 终态分支）实跑。

**不覆盖（不得据本文件推断）**：

1. **不是 integrated G2 闭合**：原派生仍是 `9/2/4/7`，本项不改写。即使 R/C 双绿也只可能推导 `11/0/4/7`，四个 deferred park（delivery、debt matrix、external inverse、fresh install）仍在分母内。
2. **不覆盖 M8-R 的 32 格**：§2 记录的 `test_g2_successor_ready.py --live` 是**保护性重跑**（确认新增文件未使其回归），**不作为 A1/M9 的正式绑定，也不改写 M8-R 的历史分母**；A2 未修改该脚本字节、未发其 marker，本文件不构成对 A1 结果的复核或重算。
3. **不回写 G2 matrix / ledger / README / M9 source binding**：本轮无 source binding、无 source pin、未重算 22 行 digest、未重新枚举 selector。待回写内容见 §8。
4. **未覆盖 ready 见证与 `runs.terminal_digest` 不一致的分支**（`v29/runtime/schema_v1.sql:811–816`）：该分支只有在 ready 行被伪造成与 run 的 digest 不符时才可达，构造它需要 bootstrap 直写 readiness——A2 范围禁止以 fixture 冒充该格，因此本项只做源码静态核对（`steer` body 含该比较且返回 `teardown_uncertain`），无 live 证据。
5. **只测单机本地形态**：macOS + 本地 Unix socket PostgreSQL 18.4、单一 disposable 数据库、fake model/tool；不覆盖真实 provider、多机、真实 owner/permit、G3/G7 消费路径。
6. **successor 后续行为不在七格内**：每格尾部用一次真实 `RuntimeWorker` 把 successor 推到 `terminal_success`，目的仅是让 owner fiber 不遗留 open run（隔离下一格）；这不是对 successor 执行语义或 `max_successors` 的验收。
7. **不是 G7 前置**：G7 只有在所选路径确实消费 terminal successor / ready 时才需要这条不变量；本文件不宣称 G7 入口条件已满足。

## 7. Investigate 结论与残余

**A2 结论：现有 `session_steer` 终态分支在七格上线性化正确，无需生产改动，故本轮不交付任何 patch。** 依据：`v29/runtime/schema_v1.sql:770–839`。

- **唯一性来源**：`pg_advisory_xact_lock(hashtextextended('v29-session:'||principal||':'||sid,24))` 先按会话串行化，再叠加 `g4_session_replay`（`requests (principal, request_key)` 主键 + FOR UPDATE）与 `session_bindings FOR UPDATE`。同 key 同字节命中 replay、同 key 异字节命中 conflict、异 key 在 binding 已切换后命中 `stale_generation`——三条败方路径都发生在任何写之前。
- **原子性来源**：successor 创建（`g4_run_create`）、receipt（`g4_write_session_request`）、binding 切换（`UPDATE session_bindings`）在同一 PL/pgSQL 函数体、同一事务内，函数体内无中间 commit；`session_bindings_run_fk` 与 `session_bindings_request_fk`（`v29/cordis/schema_v1.sql:639–644`）要求 receipt 与 run 先存在，顺序不可交换。`atomicity_subtest` 的 rollback 与重试在同一确定性 run id 上验证了全或无。
- **未 ready 前置**：ready 检查在 `runs ... FOR UPDATE` 之后另起一条语句读取 `successor_readiness`。在 `READ COMMITTED` 下这是有意的：lane 5 证明等锁期间 barrier 的提交对 steer 的下一条语句可见（不会把刚发布的事实读成过期），lane 4 证明反向顺序下 steer 先拒绝、barrier 后发布、显式重试才成功——既不漏 ready，也不自动重放拒绝为成功。
- **lane 6/7 无共享锁（如实记录，不是缺陷）**：`session_steer` 的锁闭包是 `requests → session_bindings → runs`（外加两把 advisory），`debt_resolve` 的锁闭包只有 `debts` 单行 + `debt_resolutions`（`v29/cordis/schema_v2_adaptations.sql:2724–2745`），两者没有共同加锁对象，因此这两格**不存在**可观察的等待边，脚本不伪造 `pg_blocking_pids`、不加外包 G 锁、不造 holder。替代证据是真实重叠：两个不同 backend 同时处于显式事务、holder 的未提交写在任何其他会话不可见、steer 的拒绝与零写在重叠窗口内成立。若将来要求这两格必须给出等待边，属合同变更，应改合同而不是改测试。

**残余 R-A2-1（未修，建议窄 Deep Plan 决定是否修）：声明了 successor 上限但无执法点。** `v29/cordis/schema_v2.sql:1664` 的 `run_policy()` 声明 `max_successors: 16`，但 `v29/runtime/**`、`v29/cordis/*.py` 与 SQL 函数体内均无消费者（`rg max_successors v29/runtime v29/cordis` 只命中该声明）；`g4_run_create`（`v29/runtime/schema_v1.sql:274–341`）与 `session_steer` 终态分支都不检查同 binding 已创建的后继数。因此 `binding_generation` 与后继链在语义上无上界。影响：不违反本轮四命题（每格仍唯一、原子、败方零写、未 ready 拒绝），但"策略声明的上限未被强制"与 `run_policy` 作为唯一数值出处的既有表述不一致。缺失证据：无任何 gate 断言 `max_successors` 的拒绝行为或拒绝码。建议：若产品意图是强制该上限，开窄 Deep Plan 定义拒绝码、拒绝时机（在 `g4_run_create` 之前、binding 锁内）与零写负例，再回到 Plan & Build；不建议在本项顺手实现。**本轮不实现、不改合同。**

## 8. 待回写内容（交 A1 / M9，本项不写）

1. `G2-PARK-SUCCESSOR-CREATION`：可从 `not_run` 升为**有独立 7 格 live 证据**，条件是 M9 重新枚举 selector 并绑定本脚本与候选字节；绑定前只作"本候选的实现进展"，不作正式 evidence rebind。
2. 建议的矩阵附录条目：argv `/Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/a2_m8c_successor_matrix.py --live`、exit 0、末行 `[passed] g2-m8c-successor-creation; live=yes; lanes=7; cleanup=pass`、`checks=868`、profile `g4r`（applied `1,2,3,4,5,7,8,9,10,11,12,13` 于 fresh 空库）、1 cluster 创建并销毁、7 条唯一 lane marker 且顺序为设计顺序；边界写明"不含 ready/digest 不一致分支、不含 `max_successors` 执法、不含 M8-R 32 格"。
3. 若 A1 采用 `11/0/4/7` 预期分区，需先自行完成 R 的 32 格绑定；§2 的保护性重跑不构成 R 证据，本项也不宣称该分区。
4. 本脚本进 selector 后应作为 `v29/tests/**` 新增依赖被 A1 的候选枚举纳入（A2 未改 selector，也未预生成 pin）。
