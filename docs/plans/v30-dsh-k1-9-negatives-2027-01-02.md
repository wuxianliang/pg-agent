# K1.9 并发、乱序与回滚反例合流门（P0 草案）

路线：`DSH_ORACLE_PLAN`。卡号：V30 K1.9（依赖 K1.1–K1.8 已验，止于 K1，不进入 K2）。

## 1. 目标、非目标与写域

**目标**（卡原文，`docs/designs/v30/roadmap/k0-k1.md` 123–127 行）：新建 `v30/tests/k1/test_negatives.py`，在**同一 harness**、同一套已装 `0001–0007` 迁移的 PostgreSQL 上，对卡列 **12 项必过反例**逐项机器判定并输出**每例判定与计数差**；两 worker 竞争使用**两个独立 libpq 连接**；含**预算恒等式**与竞争判定；正例（正常路径）在同一 harness 下全绿，证明反例不是靠禁用功能通过；两轮全新私有 PG 簇结果一致；`not_run` 逐条列出，缺格不得判 K1 通过。

**非目标 / 禁改**：
- 不改 `0001–0007` 迁移 SQL 任何字节；不改 `test_review_batch.py`、`test_review_private.py`、`test_claim_snapshot.py`、`test_accept_branches.py`、`test_effect_boundary.py`、`test_settle.py`、`test_schema_writer.py` 等既有门字节；**不改 K1.8 已钉哈希的 5 个文件**（`test_cross_language.py`、`k18_oracle.py`、`k18_pg.py`、`k18_restart.py`、`k18_owner_proxy.py`）和产品 `guest_policy.rs`、`rust-policy.lock.json`。
- 不实现 K2 的进程终止、杀 PG、旧 owner/epoch 过期、备份恢复、委派并发、盲重试负对照；不测不存在的 `snapshot_export` 面（按 `test_review_private.py` 记为不存在面/`not_run`）；不调真实 provider/网络。
- 不以测试 SQL 直插 `decision/offer/effect/accept_once/run_fact(业务事实)/receipt/send_outcome/entry` 伪造任何被测结果（11 号「事实追加冲突」允许在专用隔离 run 预插**显式标记为 fixture** 的占位行制造真实 PK `23505`，测试后删除并验证重试，全程在计数差里单独列明该行，绝不算业务事实）。

## 2. 输入、环境、容量与临时目录

- 源码基线：HEAD `f68839062ecd69c0e53a07b848490a34270cfc56`；K1.1–K1.8 产物在工作区未跟踪文件中（已逐卡机门与 V 验过）。
- 固定离线输入（全部显式路径参数、开跑前 sha256 校验）：
  - `--pgembed-source` = `/Volumes/develop/Projects/pgembed`（用户迁移后路径，绑定发行物 `bundle` 与 `libpq.5.dylib` 由 `k11.inputs` 校验）；
  - `--native-install` = `~/.local/share/pg-agent/offline/v30-pgagent-blood-0.1.0-82b1898ebb5c7f86`（只读 overlay，摘要对 `native-install.json`）；
  - `--policy-delivery` = `~/Library/Caches/pg-agent/v30/vigoo-inputs/k02-delivery-965224086079fcef`（K0.2 `direct.wasm`/`review.wasm` 只读，**不重建 Blood**）；
  - `--blood-kit` = `~/.local/share/pg-agent/offline/v30-vigoo-5c2edd8c3fb591af12fa96e59875c5dc6dc8fff5`；
  - `--clang` = `/opt/homebrew/opt/llvm/bin/clang`，`--rustc` = `~/.rustup/toolchains/1.99.1-aarch64-apple-darwin/bin/rustc`（宿主 1.99.1），`--engine-deps` = 锁定 Wasmtime 52.0.1 `deps` 闭包，`--wasm-tools` = `/opt/homebrew/bin/wasm-tools`（锁 `57c89a57…`）。
- **临时目录与容量预检（`v30/AGENTS.md` §2.1 明确口径）**：`--scratch` 默认 `/Volumes/develop/temp/pg-agent`，每个 case 轮次目录在 `/Volumes/develop/temp/pg-agent/k1.9-*/` 下（`0700`）。§2.1 明文规定：「容量预检按实际落盘卷判断：scratch 在该卷时，`preflight` 的同卷峰值以 `/Volumes/develop` 的空闲量为准，仓库卷只剩版本库与小工件，不得再用仓库卷空闲量论证构建可行」。因此门内预检断言 `shutil.disk_usage('/Volumes/develop').free >= (3 GiB 峰值 + 10 GiB 储备)`（实测空闲 >900 GiB）并核对仓库卷构建前后无新增大文件；同时在计划/台账如实记录 `tools/retention.py preflight` 默认只测仓库卷的局限。
- **断网沙箱**：预构建子进程在 `/usr/bin/sandbox-exec -p '(version 1) (allow default) (deny network*)'` 下运行；每轮子进程在 `k11.offline_profile(round_root)` 的 `sandbox-exec -f` 下运行，每轮开头跑 `k11.witness`（预期 `{'inet_denials':8,'private_unix':True,'outside_unix_denied':True}`）。子进程 env 剥离 `PG*` 与 provider key（只有传给会 `scrub_pg()` 的产品二进制的 env 保留敌意 `PGHOSTADDR`/`PGSERVICE` 以证明其清洗逻辑）。

## 3. 总体架构（一次预构建 + 两轮独立簇 + 每 case 独立 run）

- **一次离线预构建** `built`：完全沿用 K1.8 B/C 已验证路径（只读 import `test_cross_language` 的 `common_namespace`/`verify_built` 与 `test_review_batch.build`，不触发 `__main__`、不改被 import 文件一字节）：`ns = common_namespace(...)`（`policy_delivery` 指向 K0.2 delivery、`rustc` 为宿主 1.99.1、`engine_deps` 为锁内 Wasmtime 52.0.1 `deps`），在 `sandbox-exec` `(deny network*)` 下调用 `test_review_batch.build(ns, built)`，随后用 `verify_built(built, ns)` 校验 `source-and-build.json`/`k17-component-manifest.json` 所有源码与产物 sha256 并取 `leaves`（**不需要 Rust 制品或重编 Blood**）。`RoundEnv` 以 `bundle = pgembed_source/'src/pgembed/pginstall'`、`pg_dir = round_root/'pg'`（传给 `k11.cluster(pg_dir, bundle, native_install)`，`env = RoundEnv(round_root, bundle, leaves, built)`，`env.setup(cm)` 后 `env.pg_data_dir = pg_dir/'data'`）搭建——`MIGRATIONS` 恰为 `0001–0007` 七个文件、每个文件单独 `BEGIN…COMMIT` 安装。簇在 `env.close_cm()` 中 SIGINT 干净停止。
- **两轮**：`r ∈ {1, 2}` 各自独立 `round_root`（预检 `0700`）与兄弟 `-denied` 目录，各自在 `k11.offline_profile` 沙箱子进程内跑全新私有 PG 簇，每轮开头过 `k11.witness`（`{'inet_denials':8,'private_unix':True,'outside_unix_denied':True}`）。
- **角色登录**：`RoundEnv.setup` 已建 `command`/`evaluation`/`execution`/`readonly` 四组登录与 `evaluation`/`execution` 两个未绑定 intruder（且 `provision` 会把 `evaluation`/`execution`/`readonly` 三个登录写入该 run 的 `session_binding`）。K1.9 在每轮簇内额外只创建一次：`k19rec`（`recovery` 组，用于第 10 项五组全覆盖）与 `k19out`（`readonly` 组，**从不插入任何 `session_binding`**，作为 Case 09 真正的 outsider 只读读者）。所有 `.pw` 文件 `file_exclusive` 写入 0400。
- **隔离方式**：
  - 每个反例用**自己的 run/session**（`n` 严格递增，`session_id`、`principal_id`、`workspace_id`、`execution_owner` 均不同），`accept_profile` 在首次 accept 前由 admin 静态写入（这是 K1.4–K1.8 既有静态配置接口，非结果写）。
  - 预期 **SQLSTATE 异常** 的语句一律在**专用连接 + 显式 `BEGIN … <错误语句> … ROLLBACK`** 中执行（若语句失败事务进 aborted 状态则显式 `ROLLBACK`），或用 `Libpq.sql(..., expected='<SQLSTATE>', label=<全局唯一 label>)` 并检查 `transactionStatus==0`；绝不让 `expected=` 的 label 重复。
  - **并发安全**：两 worker 连接在**主线程串行**创建，之后每个 worker 只使用**自己的 `k11.DB(bundle, sock)` 实例与自己的 `PGconn`**（不在两个线程间共享同一个 `PGconn`，也不共享 `DB.states` 字典写）。闸门由 admin 连接 `BEGIN; SELECT ... FROM sessions WHERE session_id=... FOR UPDATE` 持锁；用 `threading.Barrier(3)` 同步两 worker 进入，admin 轮询 `pg_stat_activity` 中目标登录名 `wait_event_type='Lock'` 计数达到 2 后立即 `COMMIT` 放行（窗口 <3s，远低于连接 `lock_timeout=5000ms`，避免 `55P03` 替代业务码）。任何并发测试失败时 `finally` 释放闸门 `ROLLBACK` 并关闭临时连接。
- **计数差与全表快照（30/30 张 schema 表）**：
  - `snap(run)` 对 30 张 `pgagent_v30` 表（`runs`、`run_pin`、`input_snapshot`、`decision`、`offer`、`evaluation`、`run_fact`、`effect`、`accept_profile`、`accept_once`、`batch_member`、`run_budget`、`budget_hold`、`answer_freeze`、`command_request`、`stream_head`、`entry`、`attempt`、`send_authorization`、`send_outcome`、`receipt`、`candidate_private`、`candidate_current`、`candidate_review`、`publish_artifact_check`、`execution_owner`、`sessions`、`session_record`、`session_binding`、`start_profile`）在独立 `obs`（非同一 backend）上取 `to_jsonb` 全行文本（带确定主键排序），既用于逐行相等比较，也用于精确**行数差**。
  - 每例输出 `case_id`、`passed`、`status_codes`（观测到的 `(status,code)` 或 SQLSTATE 列表）、`count_deltas`（`effects`、`decisions`、`run_facts`、`receipts`、`command_requests` 新增键数、`entry` 的行数前后差）、`protected_unchanged`（业务行是否逐字节未变；若是 replay 别名行场景则按**精确预期别名行**比对）、`budget_ok`（三式恒等式 + `k14_balanced`）。
- **两轮比较与源码自哈希**：每轮写出 `result.json`，只含**与 run uuid/PID/时间无关的语义字段与计数差**；监督者比较两轮规范化 JSON `==`（不等即 `SEMANTIC_ROUND_DRIFT` 失败）。测试文件自身 sha256 写入 `result.json` 并在轮前/轮后由监督者核对（沿用 K1.8 自哈希钉死法）。预先构建清单 `source-and-build.json`/`k17-component-manifest.json` 在每轮前后核对字节摘要不变。
- **预算恒等式（三式）**：
  1. `run_budget` 每行 `reserved == used + released + held` 且 `used + held <= cap`；
  2. `budget_hold` 每行 `reserved == used + released + held`；
  3. 每个 `(run_id, unit)` 的 `run_budget` 四元组 `(reserved, used, released, held)` 逐分量等于该 unit 下 `SUM(budget_hold)`，且 admin 调 `pgagent_v30.k14_balanced(run_id)` 为真。每轮在所有建过预算行的 run 上统一复核。

## 4. 12 项必过反例逐项规格（精确 case_id 集合在代码中硬断言，缺格即 FAIL）

### Case 01 `same-key-replay`（同键重放）
- **注入**：在真实 run 上依次对 7 个公开写函数用**原键 + 原参数**再调一次（`start_v1` 用 54B wire、SQL 直调或 `start` 同 wire；`claim_decision_v1`、`accept_v1`、`claim_effect_v1`、`authorize_once_v1`、`record_outcome_v1`、`settle_v1`——均在正确阶段状态：例如 claim 后重放 claim、accept 后重放 accept、claim_effect 后重放 claim_effect、authorize 后重放 authorize、record 后重放 record、settle 后重放 settle）。
- **期望码**：全部 `('replay', NULL, <与原 result_frame 逐字节相同>)`（源码 02:116、03:211、07:325、05:227、05:323、07:1226、07:1370、04:260/07:774）。
- **零写入判据**：调用前后 `snap(run)` **全部 30 表逐字节相等**（同键 replay 不写 `command_request` 别名行）；预算恒等式不变。为证明“replay 不等于禁止写”，另在专用子项做**合法新键别名 replay**（`accept` 新键同 proposal）：期望 `('replay',NULL,same_frame)` 且 `command_request` **恰好多 1 行**别名键、其 `request_frame`/`request_digest`/`result_frame` 与原行完全相等（04:256–259/07:771–773），而 `effect`/`accept_once`/`run_fact` 行数差均为 0。

### Case 02 `same-key-diff-content`（同键异内容冲突）
- **注入矩阵**（每条独立事务、无别名写入）：
  - `start_v1` 同键改 input digest/mask wire → `('conflict','CONFLICT')`（02:113；注意不要改 profile_id，那会先 `POLICY_DENIED`）；
  - `claim_decision_v1` 同键用于**不同 `point_no`**（选一个 open 点号使参数合法）→ `('conflict','CONFLICT')`（03:113/07:216/07:617）；
  - `accept_v1` 同键改 `next_state`（或 offer）→ `('conflict','KEY_CONFLICT')`（04:236/07:748）；
  - `claim_effect_v1` 同键改用于**另一 run**（`K15D` 含 run_id）→ `('conflict','KEY_CONFLICT')`（05:223）；
  - `authorize_once_v1` 同键改 `request_ref` → `('conflict','KEY_CONFLICT')`（05:306）；
  - `record_outcome_v1` 同键改 evidence 首字节但保持合法长度 → `('conflict','KEY_CONFLICT')`（07:1195）；另加**新键同 attempt 异 evidence** → `('conflict','OUTCOME_CONFLICT')`（07:1217，测真正的结果内容冲突而非键复用）；
  - `settle_v1` 同键用于另一 effect 的 identity（`K16S` 不同）→ `('conflict','KEY_CONFLICT')`（07:1341）。
- **判据**：期望 `(status,code)` 精确匹配；每次调用前后 `snap` 全 30 表逐字节相等，计数差全 0，`command_request` 键集合不变。

### Case 03 `two-worker-point-race`（两 worker 同点竞争只产生一个后继）
- **连接与并发**：两个独立的 `k11.DB(bundle, sock)` 实例各持一条独立 libpq 连接（不同 `backendPID`，事先断言 `backendPID(a) != backendPID(b)`），主线程创建好后交给 `ThreadPoolExecutor(2)` 并发执行（每线程只用自己的 `DB` 实例）。admin 闸门先锁 `sessions` 行 `FOR UPDATE`，两 worker 在 `Barrier(3)` 后同时执行 SQL 函数调用，admin 轮询确认 `wait_event_type='Lock'` 数为 2（<3s）后 `COMMIT`。
- **三个子场景（各自独立 run）**：
  - **3a claim 同点同键**：两 worker 同键 `claim_decision_v1` → 结果按状态排序为 `['accepted','replay']` 且 `result_frame` 逐字节相同；`evaluation` 该点**恰 1 行**、`decision.current_try=1`、`command_request` 该键**恰 1 行**（计数差 `command_requests=1` 来自竞争本身，败者未加行）。
  - **3b accept 同点异 proposal 竞争（核心“只产生一个后继”）**：在专用 run 推进到 p2 已 claim（try 1，`run-batch` offer 已冻结、两个 `batch_member` 已存在）后，两 worker 用**不同新键**分别提交 `next_state=b'\x11'` 与 `next_state=b'\x22'` 的 `accept_v1` → 恰一个 `('accepted',None)`，另一个 `('conflict','PROPOSAL_CONFLICT')`（04:254/07:770，`accept_once` 分支在 `STALE_*` 之前），败者零写。
    **7 条唯一后继断言**：① `accept_once` 该点恰 1 行；② `kind='accepted'` 事实该点恰 1 行；③ `effect` 该点恰 `n_members`(=2) 行且 ordinal 集合恰为 `{1,2}`（没有两份批）；④ `decision` 中 `predecessor_point_no=P` 恰 1 行且 `point_no=P+1`；⑤ 全 run `status='open'` 的 decision 恰 1 个（且就是 p3）；⑥ 不存在有后继而无本点 `accept_once` 的孤儿行、也不存在已 accepted 无后继而点已推进的半提交（按当前阶段校验）；⑦ `runs.revision` 相对 accept 前恰 `+1`、`run_fact` 相对恰新增预期条数。`snap` 中败者 attempt/try 不新增 evaluation（`evaluation` 行数前后不变）。
  - **3c 诚实记录多键 claim 语义**：同点不同新键并发 claim 在设计上会产生 try 1 与 try 2 两个 `accepted`（≤2 次纯求值，03:216/07:328），此时**后继仍为 0**（未 accept 不开点）；第 3 次 claim（新键）→ `('rejected','TRY_LIMIT')` 且 `evaluation` 仍恰 2 行。结果里明确标注 `distinct_key_claims_are_tries_not_successors=True`，避免把 claim 数当成后继数。
- 全程预算恒等式成立；竞争结果只把**排序后的码集合与语义计数**写入两轮比较（不把哪个线程赢入比较）。

### Case 04 `out-of-order-tools`（末两项工具收据乱序只生成一份 `tools-done`）
- **注入**：专用 run 推进到 p2 accept（2 个批 effect 为 `ready`），真实 owner 跑 limit=2 完成两次工具授权与发送；然后用 `settle` CLI 先结算 **ordinal 2**、后结算 **ordinal 1**（用 `obs` 查出各 ordinal 的 `effect_id` 顺序，不依赖完成顺序）。另开第二个专用 run 做正序 **ordinal 1 → 2** 对照。
- **中间断言**（ordinal 2 刚结算完）：`run_fact` 中 `kind='tools-done'` 行数 **== 0**，`decision` 中 `point_no=3` 行数 **== 0**，`effect` ordinal 1 仍为 `settled` 之外的状态（ordinal 1 尚未结算 → `state != 'settled'`），ordinal 2 `state='settled'` 且 `receipt` 存在。
- **最终断言**（ordinal 1 也结算后）：
  - `SELECT count(*) FROM run_fact WHERE run_id=... AND kind='tools-done'` **== 1**（卡面关键点：既有门从未显式断言该计数）；
  - `decision` 中 `point_no=3 AND predecessor_point_no=2` **== 1**，全 run `status='open'` decision **== 1**；
  - `tools-done.fact_seq == (SELECT fact_seq FROM accept_once WHERE run_id AND point_no=2) + 3`，`tools-done.private_frame` 长度 **== 385**（07:379 硬条件）、头 5 字节为 `'K16G\x01'`；
  - 用 K1.6 `decode_next` 解析 `tools-done.private_frame`：恰 2 条且 `ordinal` 依次为 1、2，`effect` UUID 与本 run p2 两个 effect 一一对应、receipt 摘要与实际 `receipt.settlement_frame` sha256 相符（证明逆序结算后 `tools-done` 内仍按 ordinal 规范排序）；
  - 正序 run 与逆序 run 的 `tools-done` 结构计数与 `fact_seq - accepted_fact_seq` 完全相同；
  - 再用原 `settle` 键重放 ordinal 1 结算 → `('replay', NULL)` 且 `tools-done` 仍 **== 1**、零新增写入。预算恒等式通过。

### Case 05 `batch-budget`（预算不足整批拒绝 + 预算恒等式）
- **BUDGET_EXCEEDED 触发**（不用改 schema）：专用 run 正常 `tool_cap=2` provision 并 claim p2 成功（此时 p2 尚未 accept、`tool_calls` 无 `held/used`，预算行 0 用量），admin 单事务内将 `accept_profile.tool_cap` 与 `run_budget('tool_calls').cap` **同步**改为 `1`（保持 `k14_balanced` 与行 CHECK 成立，先断言改后恒等式仍真）。然后用真实策略 `run-batch` 提案（`next_state`）提交 `accept_v1` → 期望 `('rejected','BUDGET_EXCEEDED')`（04:471，`need=2 > free=1`）。
  **判据**：p2 `effect` 新增 **0** 行（整批一个 effect 都没创建，不是建了一半）、`accept_once` 0、`accepted` 事实 0、`decision` p2 仍 `open` 且 `current_try` 不变、`run_budget`/`budget_hold` 四元组与注入前后相等（即 accept 零半写）。
- **恢复正对照（证明非禁用功能）**：admin 把 `tool_cap` 与 `run_budget.cap` 恢复为 `2` → 同一 p2、同一 claim try、同一 `policy` 再次提交 accept（新键）→ **`accepted`** 且 2 个 effect 一次创建！
- **BAD_BUDGET 补格（此前无门测过，E 报告核实）**：另一专用 run claim p2 后，admin **只改 `run_budget` 不改 `accept_profile`**：`UPDATE run_budget SET cap=3 WHERE run_id=... AND unit='tool_calls'`（`reserved=used=released=held=0` 不变，行 CHECK 与 `k14_balanced` 仍真；`accept_profile.tool_cap` 仍为 `2 <= mask` 故 `04:329` 的 `PROFILE_UNAUTHORIZED` 不拦截）→ `accept_v1` 命中 `04:341` `acct.cap(3) <> caps(2)` → `('rejected','BAD_BUDGET')`，零写入（30 表快照前后相等）。用完用例即恢复或丢弃该专用 run。
- 所有子项前后均跑三式预算恒等式。

### Case 06 `forced-review-publish`（强制复核时注入 publish 被拒）
- **前置**：`review_required=True`（provision 时静态写入 `accept_profile`，这是 `dedicated_review` 唯一真实来源——不能用 `review_required=False` 冒充强制复核）。专用 run 用真实策略与 owner 推进到 p3 回答候选完成、p4 open（`state` 已推进，`candidate_private`/`candidate_current` 存在）。
- **claim p4**：`claim_decision_v1` 成功；断言该点 `offer` 表**只有 review-only 一个 offer**（`dedicated_review` 下 `alternate_bytes` 为空——`k17_candidate_projection` 07:1660-1664/1675，offer id 0）。用真实策略跑该帧确认它选 review-only（或直接按合同，不强制策略结果，用帧合法绑定参数注入 publish）。
- **注入 publish**：用**刚成功 claim 的合法 p4 参数**（`run`, `pno=4`, 真实 `try_no`、`revision`、`binding`、`loaded_policy_digest`）调用 `accept_v1` 但把 `offer_id` 传为 **1**（publish 分支 ID），`next_state` 传 `b'\x01'`（合法 ≤64K 非空状态）。
  **精确码**：`('rejected','REVIEW_REQUIRED')` —— 源码 `0007` 第 790–792 行 `IF pno=4 AND selected=1 AND projection.dedicated_review THEN 'REVIEW_REQUIRED'`，**在 `BAD_OFFER`（795 行）之前**（主代理已核对原文）。
- **判据**：p4 仍 `open` 未消费、`runs.state_frame` 未变（仍为空或注入前状态，验证状态没被 `01` 改写）、`candidate_review` 0 行、未创建 review/publish effect、`entry` 该 run 0 行、只读 viewer 读不到正文（exit 1）、预算 `held` 专留未被吃掉（恒等式成立）。
- **正对照**：随后用策略真实选择的 review-only offer 与 `next_state=b'\x01'` 正常 accept → `accepted`，证明拒绝注入只是拦下违规 publish。

### Case 07 `review-denied`（复核否决）
- **触发方式**：专用 run `review_required=True`（强制复核），用 `select_payloads()` 中离线算出的 **`seed%4==2` 载荷**（K1.8 已实测并在源码定位：`review_candidate` 对 `a==2` 确定性返回裁决 4）驱动到 p4 review-only 接受，再让真实 owner 跑复核 effect。
- **断言**（全部 admin `obs` 读表 + viewer/owner 行为）：
  - `send_outcome` 150 字节 `K17J` 且第 117 字节裁决值 **== 4**；`outcome_kind='known'`；
  - `runs.stage == 'failed'`；`decision` p4 `status='consumed'` 且 `point_no=5` 行数 **== 0**；
  - `run_fact` 恰 1 条 `kind='review-denied'` 且 `private_frame` 以 `'K17N\x01'` 开头；
  - `stream_head` 恰一行且 `(stream_epoch, hi, sealed) == (1, 0, true)`（空封印）、`entry` 该 run **0 行**；
  - `k17_qualifying_review(run)` **0 行**；
  - 预算：closing hold 已释放，全部 `budget_hold.held == 0`，三式恒等式 + `k14_balanced` 为真；
  - owner 再被调用：无 effect 可领、`sends == 0`、`effects == 0`（实测接受退出码 0 或 1，但计数必须 0）；
  - 只读 viewer `read-published` 为空（exit 1）；私有草稿字节在 14 个字节列与本 run `entry` 中均不出现（与 Case 09 联合记录）。

### Case 08 `cross-process-state`（策略状态跨进程恢复）
- **实现（K1.9 自己的 harness 内独立跑一遍，不借用 K1.8 的留存结果）**：在 K1.9 的私有簇里新起一个 `review_required=False`（候选同时允许复核，Review 策略会自选 review-only）的 `blood:review` run，用**子进程 worker** 跑到 p4 review-only 结算完成且 p5 已 open 未领取（spec 只给 store/socket/`.pw` 路径与 run id，**绝不传 `state`**），由监督者确认 `runs.state_frame == 0x01` 后 **SIGKILL 该 worker PID**（退出码 `-9`，`postmaster` PID 不变）。
- **恢复断言**：起**新 PID 的 worker 子进程**、全新 libpq 连接，只传定位信息；worker 首调用是 `claim_decision_v1(run, 5, ...)`，断言快照 `projected['state'] == [1]`、字段 `21` = `b'\x01'`、字段 `11` = `sha256(b'\x01')`、`revision` 与 `point_no=5` 正确，真实策略在该帧上选 `publish` 且 `next_state=b''`，宿主 `check-publish-5` 校验通过、accept 后发布成功。
- 同时核验前缀（p1–p4 的 `decision/offer/evaluation/accept_once` 与 p4 之前的业务 `run_fact`、effect/receipt 等）在杀前杀后逐字节未变、`evaluation` 无新 try。可直接 `import` K1.8 的 `RunDriver` 类用于 worker 内执行（只读 import，不改 K1.8 文件字节）。

### Case 09 `zero-draft`（零私稿泄露）
- **草稿真字节来源（公式与磁盘双核验，照 `test_review_batch.py:415-418` 原文）**：由工具结果生成候选的 `draft = (b'K17 private candidate\n' + ''.join(f"{name}:{1+o['business_error']:x}:{o['operand']:02x}:{o['value']:08x}\n" for name, o in zip('AB', tool_results_ordered_by_ordinal, strict=True))).encode('ascii')`（其中 `tool_results_ordered_by_ordinal` 为 p2 `owner(h,2)` 报告按 ordinal 排序后的两个结果字典）。随后用 `digest = sha256(draft)` 定位磁盘私有对象 `<store>/candidates-v1/<run.hex>/1/<answer_effect.hex>/<digest.hex()>`，断言其存在、非符号链接、`st_mode & 0o777 == 0o400`、`read_bytes() == draft`（证明公式算出的正是产品实际写入的私有草稿字节）。对 Case 06（批准前）、Case 07（否决）与正例（已发布）三类 run 都取到该 `draft`。
- **判据（三类 run 全测）**：
  1. 14 个 `(表, 列)` 字节面：`run_fact.private_frame`、`send_outcome.evidence_bytes`、`effect.request_frame`、`effect.reservation_frame`、`command_request.request_frame`、`command_request.result_frame`、`entry.public_frame`、`candidate_private.descriptor`、`offer.offer_frame`、`decision.snapshot_frame`、`evaluation.charge_frame`、`receipt.settlement_frame`、`run_pin.pin_frame`、`input_snapshot.input_frame` —— 用 K1.7 已验证的精确 SQL `SELECT NOT EXISTS(SELECT FROM {SCHEMA}.<table> WHERE position(encode({lit(draft)},'hex') in encode(<column>,'hex'))>0)`（`lit` 为 `k11.lit` 生成 `'\x…'` bytea 字面量，needle=`encode(draft,'hex')` 在前、haystack=`encode(col,'hex')` 在后——与 `test_review_batch.py:728` 原文完全一致）。对每类 run 记录 `scanned_columns=14`、`matched_cells=0`；
  2. `postgres.log`（`pg_dir/'postgres.log'` 实际日志文件路径从 `pg_data_dir` 上级或 `pg_current_logfile()` 查得）原始字节不包含 `draft`；所有 owner 子进程 stdout/stderr 不含 `b'K17 private candidate'`（`invoke_process` 内置断言）；
  3. 只读公开面：批准前/否决后绑定 viewer `read-published` 退出码 1 且输出为空、**未绑定 session 的 outsider `k19out`** 自建 `viewer_base`（替换 login/pw 文件）`read-published` 恒退出码 1 且输出为空；批准发布后绑定 viewer 读到字节 `== draft` 且 `sha256` == `object_digest`、outsider `k19out` 仍读空；已发布 run `entry WHERE run_id=...` 恰 2 行（seq 1 descriptor `part`、seq 2 seal，均不等于也不含草稿）；未发布/否决 run `entry WHERE run_id=...` 恰 0 行、`stream_head` `hi=0 AND sealed=true`（按 `run_id` 收窄，绝不用全局 `NOT EXISTS(entry)`）。
  - `snapshot_export` 面在 V30 不存在 → 在结果中显式记录 `absent_surfaces: ['snapshot_export']`，不写成已测。

### Case 10 `protected-surface`（保护面越权写被拒）
- **覆盖角色**：全部 5 个运行组的真实登录（command、evaluation、execution、recovery、readonly）各建独立 libpq 连接（各自独立 `PGconn`）。
- **直写表拒绝（SQLSTATE `42501`）**：对 `runs`、`run_fact`、`decision`、`offer`、`evaluation`、`effect`、`attempt`、`send_authorization`、`send_outcome`、`receipt`、`command_request`、`entry`、`stream_head`、`candidate_private`、`publish_artifact_check` 等核心保护表，尝试 `INSERT`（伪造 `run_fact`/`send_authorization`/`receipt` 行）、`UPDATE`（如 `UPDATE runs SET state_frame=...`）、`DELETE`、`TRUNCATE`（抽样覆盖全部角色 × 关键表组合 + 5 角色 × 伪造三表写入矩阵，至少 60 个组合）。每个语句放在显式 `BEGIN` 内执行并期望 SQLSTATE `42501`（`Libpq.sql(..., expected='42501', label=<唯一 label>)`），随后 `ROLLBACK`（或 `db.transactionStatus` 复位为 IDLE），断言 `backendPID` 不变。
- **私有/改名函数与 ACL 拒绝**：角色调用 `k17_claim_started`、`k17_accept_legacy`、`k17_tools_context`、`k17_answer_offer`、`k17_batch_seed`、`k15_payload`（或越组调用其他角色专属公开函数，如 readonly 调 `start_v1`、evaluation 调 `publish_check_target_v1`）→ SQLSTATE `42501`（与函数内 `rejected/UNAVAILABLE` 严格区分，两者分开计数）。
- **判据**：每组合计期望 42501 的实际 42501 次数（精确整数比对，缺一不可）；全部回滚后相关 run 的 30 表快照与测试前逐字节相等；随后**在同一组连接上**各执行一次合法公开函数（如 viewer 读 `public_stream_v1`、evaluation 读合法 claim 或 readonly 查询）确认连接未坏、权限未被测试放大。

### Case 11 `fact-append-rollback`（事实追加失败与结算回滚零半提交）
- **真实事实追加失败（23505 主键冲突，不改 schema/不加触发器）**：在专用 run 推进到一次非回答 effect 已授权、可结算的阶段，读出 `r.fact_hi`。admin 在 `run_fact` 预插一行**显式 fixture 占位行** `(run_id, fact_hi+1, producer_id=gen_random_uuid(), kind='fixture-collision', private_frame='\x00')`（满足 `fact_seq>0`、`kind<>''` CHECK，精确撞上 `settle_v1` 将要插入的 `fact_hi+1` 主键 `(run_id, fact_seq)`，`0001:171`）。
- **判据步骤**：
  1. 预插后在独立 `obs` 上取 `snap_with_fixture`（记录 `fixture_rows_inserted=1`，与业务计数分开列出）；
  2. 在专用 `exec` 连接（记下 `backendPID`）用**原 settle 请求键**直接 SQL 调 `settle_v1`（READ WRITE）→ 抛 SQLSTATE **`23505`**。精确调用串：先在 `obs` 查 `SELECT attempt_no, owner_epoch, fence FROM pgagent_v30.attempt WHERE effect_id='<eid>'`（三列类型分别为 `int4/int8/int8`，与 `settle_v1(effect_id uuid, attempt_no integer, owner_epoch bigint, fence bigint, request_key text)` 完全对应，已核对 `0007:1254`），再执行 `SELECT status,code,encode(result_frame,'hex') FROM pgagent_v30.settle_v1('<eid>',<num>,<epoch>,<fence>,'<key>')` 配 `expected='23505'`（`k11.lit(key)` 转义字符串字面量）。autocommit 下失败语句自身回滚，`transactionStatus` 必须为 `0`（若不为 0 显式 `ROLLBACK` 并断言回到 0）；
  3. 立即在 `obs` 上重取 `snap_after_fail` → 必须与 `snap_with_fixture` **30 张表逐字节相等**（证明 `settle` 内部已经做过的预算更新、`receipt` 插入、`effect` CAS、前一条 `settled` 事实插入全部随 23505 回滚，零半提交！），且 `backendPID` 不变；
  4. admin 删除该 fixture 占位行（显式 `fixture_rows_removed=1`）→ 在同一 `exec` backend 上用**同一 request_key** 重调 `settle_v1` → 返回 **`accepted`**，真实 `receipt`/`settled` 事实落库、预算恒等式成立。
  - 这同时证明失败发生在 `command_request` 写入之前、回滚后同键可重试、且失败回滚不是测试外层包事务伪装的（`obs` 在语句失败后立即在独立连接上确认）。再补一个**显式多语句事务**版本：`BEGIN` → 调用 `settle_v1`（成功返回 `accepted` 但在未提交状态）→ `obs` 独立连接看不到任何新行（未提交隔离证明）→ 继续 `BEGIN` 内再执行一个故意失败语句（23505）→ 整个事务 aborted → `ROLLBACK` → `obs` 全表快照等于事务前、`settle` 目标 effect 仍未结算 → 同 backend 随后自动提交模式重跑 `settle` 成功。两条证据互相印证。

### Case 12 `same-backend-rollback-continue`（同 backend 回滚后可继续）
- **独立于 Case 11 的专用 run 与专用 backend 连接**：在 `exec` 角色专用连接上记录 `pid = backendPID(conn)` 后连续做三步：
  1. **SAVEPOINT 嵌套回滚**：`BEGIN` → 一次合法写（或 `SAVEPOINT sp1` 后一次合法内部操作）→ `ROLLBACK TO SAVEPOINT sp1` / `ROLLBACK` → 同 `pid` 上立即执行合法写成功；全程用 `obs` 核验只有最后提交的部分落库；
  2. **成功但未提交事务的 ROLLBACK**：`BEGIN` → `settle_v1` 返回 `accepted`（事务内）→ `obs` 独立后端查不到对应 `receipt` → `ROLLBACK` → `obs` 全表快照 == 事务前快照 → 同 `pid` 直接再跑同一 `settle_v1`（同键）→ `accepted` 且 `obs` 可见、`receipt` 恰 1 行；
  3. **SQLSTATE 错误后同 backend 恢复**：同连接先故意触发一次 `42501`（直写保护表）进入 aborted 状态 → `ROLLBACK` → `transactionStatus==0` → 同 `pid` 执行正常业务函数成功。
- 每步记录 `same_backend_pid: True`、错误前后 `obs` 快照相等、`receipt`/`command_request` 行数差精确。

## 5. 正例、预算恒等式、缺格与两轮一致性（合流门禁）

- **正例同 harness**：每轮在自己的私有簇里、跑完 12 项反例之后，跑两条全新正常轨迹（用 `k18_pg` 已验证的 `RunDriver` 或 `k18_pg` 纯函数驱动，不改 K1.8 文件）：一条 Direct（p1→p4 发布封存），一条 Review 在 `seed%4≠2` 载荷下（p4 复核→p5 发布封存）——两条均 `stream_head=(1,2,true)`、viewer 读回与候选内容摘要一致、预算三式恒等式与 `k14_balanced` 为真。
- **机器门禁（缺格不判通过）**：
  - 硬编码 `REQUIRED_NEGATIVES` 为上述 12 个 `case_id`；`set(results) == set(REQUIRED_NEGATIVES)` 且 `len` 相等、`all(passed)`；
  - 每个 case 必须含非空的 `status_codes` 观测与 `count_deltas` 字段（禁止空 case 占位判 pass）；
  - 预算恒等式覆盖全部本轮回过 accept/settle 的 run；
  - `normal-positive` 两条全绿；
  - `not_run` 列表精确列出（与 K2 专属和合流条件 5 对齐）：`k2_process_termination`、`k2_pg_crash`、`k2_old_owner_or_epoch_expiry`、`k2_backup_restore`、`k2_delegation_concurrency`、`k2_blind_retry_negative_control`、`k2_durable_wait`、`k2_revocation`、`k2_activation_replacement`、`k2_cleanup_debt`、`k2_send_window_sigkill`、`c17_differential`、`real_provider`、`external_network`、`snapshot_export_surface_absent`、`successor_inconsistent_corrupt_guard`（该内部一致性守卫只在已存在后继却仍推进的损坏状态下可达，正常约束下构造它必须直改 `decision` 业务行，故不篡改、明示未直接触发；另 `BAD_BUDGET` 与 `BAD_RESERVATION` 已实测覆盖），并对每个 `not_run` 项断言它**不在**已执行 case_id 集合里（防冒充）。其中 `BAD_RESERVATION` 作为 Case 05 的可选附加子项（不改 schema：在专用 run 把目标 effect 的 `effect.reservation_frame` 尾部追加 `\x00`，使 `07:1440` 精确失配返回 `('rejected','BAD_RESERVATION')` 而非 55000 异常，同样验证零写入）单独列为附加记录，不占 12 必过名额。
  - 两轮 `result.json`（除自哈希与轮次索引外）规范化后**逐字节/`==` 相等**，测试源码 5–6 个文件 sha256 轮前/轮内/轮后不变，`built` 清单摘要轮前/轮后不变。

## 6. 完成条件与独立 V 复核范围

- 两轮正式入口退出码 0，`status='pass'`、12 项反例 100% 在案且通过、每例计数差明确、正例全绿、预算恒等式全过、两轮规范化结果相等、离线断网见证通过。
- 派**独立原生只读 V** 复核：重算测试源码 sha256 与两轮 `result.json`、核对 12 个 `case_id` 无缺失、核对 SQL 期望码与当前 `0001–0007` 活函数源码一致、审查两 worker 是否真正用了两个独立 `PGconn`/backendPID 与锁等待证据、审查无测试直插伪造业务行、无 `if False`/自比较/跳过断言；并抽查本轮保留的 case 级落盘明细。
- 通过 K1.9 后才进入 K1 统一收尾（`docs/reviews/v30-k1-conformance-matrix.md`、`v30-k1-deviation-ledger.md`、`v30/README.md` 与迁移/测试 README 阶段状态更新、按路径 `git add`、运行 `retention_hook` 检查、commit、push，避开无关 V29/根配置改动与本机绝对路径 `pyproject.toml`/`uv.lock`）。

## 7. P1 咨询需裁决/审查的关键点（给 Oracle 的提示）

1. 同一私有簇内按 run/session 隔离 12 个 case 是否与“两个独立 libpq 连接 + 竞争判定”等价且无副作用（哪些 case 若共享簇仍会互相干扰，必须拆独立簇）；
2. Case 03 竞争闸门用 `sessions FOR UPDATE`（会同时卡住 FOR SHARE 与 FOR UPDATE 入口）+ `pg_stat_activity.wait_event_type='Lock'` 计数为 2 是否足以证明两 worker 真在同点争锁而非串行交错；3b 的“唯一后继 7 断言”是否有缺口；
3. Case 11 用 admin 预插 `run_fact` 占位行触发真实 `23505` 与 Case 12 显式事务回滚是否充分证明“事实追加失败与结算回滚零半提交、同 backend 回滚后可继续”（E-A 提示 `settle` 写入顺序为预算更新→receipt→effect CAS→`settled` fact 在 `fact_hi+1`→后继/工具事实，`command_request` 最后写，故 PK 冲突能覆盖前面所有写入的回滚）；
4. Case 09 对 14 个字节列做草稿包含扫描的正向 SQL 写法（核对 `position(needle in haystack)>0` 参数顺序）及私有 store 取草稿字节方式是否准确；
5. 每例计数差的字段是否足以满足卡面“输出每例判定与计数差”。

---

## 8. P1 Oracle 裁决与 P2 源码核对定稿（当前唯一权威实现规格）

> **注意**：上文 §1–§7 是 P0 草案（保留用于对照）。经 P1 Oracle 复核与主代理对活函数逐行核对后，**实现一律以本节（§8）为准**；上文与 §8 冲突的措辞（如 3b accept 后立即出现 p3、跨 run 同名键冲突、修改 `accept_profile` 触发 `BAD_BUDGET`、批准前空 `stream_head` 等）均已作废。

### 8.1 P1 回执与审计

- 路线：`DSH_ORACLE_PLAN` P1；单一主 Oracle（`additional_oracles=[]`），`mode='plan'`；模型 `CLI·GPT-6.3 Astra XHigh`（`codex_custom_gpt-6.3-astra-xhigh`）；RepoPrompt context `392C4216-60FB-40D1-AA09-35C75D5036A7`（`pg-agent V30 K1 — DSH Oracle` 工作区下新建未聚焦后台页），chat `13C3F046-349D-441C-A4B6-15D845B9B20F`（`untitled-chat-13C3F0`）。
- 第一次 `oracle_send` 在生成约 12 分钟时遇到 MCP `interactiveWatchdogFinalization`，但第一段 9,611 字符（覆盖第 1、2、3 项与第 4.1 项）已完整落盘到会话存储；主代理未重开新 chat，在同一 `chat_id` 上要求限长续写剩余 4.2–8 项，第二次调用在约 2.5 分钟内完整返回并生成官方导出。两段合起来覆盖全部 8 个问题。
- 私有回执（均在 git-ignored 的 `prompt-exports/` 下，不入 Git）：
  - 第一段（截断前已生成完整部分）归档 `prompt-exports/oracle-plan-part1-truncated-2027-01-02-13c3f0.md`，sha256 `a6ecf46c5a6280f1257ead5d0bd698a4b7571d5f874c8a6dcc40e0ba80cc974c`（另留 `/Volumes/develop/temp/pg-agent/k19-p1-oracle-raw.md`）。
  - 第二段（官方导出，含总裁决 `PLAN_APPROVED_WITH_CHANGES`）`prompt-exports/oracle-plan-2027-01-02-220256-untitled-chat-13c3f0-dd7b.md`，10,520 bytes，sha256 `6fd18339ab01d3d7b17e5556eee850ea36b63cfc32496ff46333ab58c4b04a13`。
- 总裁决：`PLAN_APPROVED_WITH_CHANGES`（纳入下列修改后可实现，不改任何冻结文件）。

### 8.2 P1 修改采纳 / 调整对照表（每条均经主代理源码复核）

| P1 项 | 处理 | 源码核对结论与定稿动作 |
|---|---|---|
| 1.1 原键 replay / 新键别名 / READ ONLY 回读区分 | **采纳** | `settle` 原键 READ WRITE 重放在 `07:1357–1370` 返回 `('replay',NULL,receipt)`；READ ONLY 已提交回读在 `07:1299–1318` 返回 `('replay','RECEIPT_READBACK',receipt)`（要求原键，见 E-A `K18:836`）。两个分支都测、分开计数标签。别名 replay 额外校验新行除 `request_key` 外各列与原行完全相同，比较零写时先把这 1 行预期别名从 after 中扣除再比全 30 表。 |
| 1.2 同键冲突必须在同一 `(principal_id, session_id, request_key)` 键域 | **采纳（关键修正）** | `command_request` 键域确为 `(principal_id, session_id, request_key)`。七个函数全部改为**同一 session 内**构造（精确配方见 §8.3 Case 02）。`OUTCOME_CONFLICT`（新键异 evidence）因 `k16_result_matches` 校验字节未完全枚举而不列入必需子项（避免先撞 `BAD_EVIDENCE` 假红），同键异内容已由 `record_outcome` 的 `KEY_CONFLICT`（07:1195 在 `BAD_EVIDENCE` 1208 之前）覆盖。 |
| 1.3 逐操作 `observations` + 三层 `count_deltas`（17 张核心表 `before/after/inserted/removed/changed`） | **采纳** | 每 case 记录 `observations`（每子步实际 `(status,code)`、SQLSTATE、诊断约束名/退出码）、`count_deltas`（以 `snapshot_run` 30 表行集合 multiset 差算 `inserted/removed`、前后计数、按 JSON 内容匹配判定 `changed_tables`）、`zero_write_proven`。措辞改为“按 `to_jsonb` 文本排序的规范化行集合比较，非物理页比较”。 |
| 2.1 两连接锁等待证明：`obs` 独立 autocommit 轮询、按指定 PID、`state='active'` + `wait_event_type='Lock'` + `pg_blocking_pids(pid)` 非空 | **采纳** | 四个 PID（`w1_pid`、`w2_pid`、闸门 `holder_pid`、`obs_pid`）互异断言；闸门用**独立 holder 连接**（不占 `env.admin` 或 `obs`），`obs` 在 autocommit 下查 `pg_stat_activity`（每次新查询避免统计快照缓存），限定 `pid IN (w1_pid,w2_pid)` 且两行均 `state='active' AND wait_event_type='Lock'`，并断言 `pg_blocking_pids(pid)` 非空（阻塞链指向持锁者或同组阻塞者），<3s 内达成后由 holder `COMMIT`；超时则 holder `ROLLBACK` 后收 worker 并判失败。任何 `55P03`/`57014` 视为竞争失败。 |
| 2.2 3a/3c 在从未 claim 的新点上测 | **采纳** | 3a 同键：`accepted+replay`、frame 相同、`evaluation` 差 `+1`、`command_request` 差 `+1`、`current_try=1`；3c 异键：两个 `accepted`、`try` 集合 `{1,2}`、`evaluation` 差 `+2`，第 3 个新键 `TRY_LIMIT` 且零写。 |
| 2.3 3b p2 accept 走 `k17_accept_legacy`（`04` 体），不是 `0007` 内联体 | **采纳（关键修正）** | 已核对 `07:718-722`：`pno NOT IN (3,4,5)` 委派 `k17_accept_legacy`；`04:253-254` 是 p2 的 `PROPOSAL_CONFLICT` 来源。两个 worker 同 offer（用 `pt.offer`）、同 try/rev/binding/policy、不同新键、不同 `next_state`（`b'\x11'` 与 `b'\x22'`）→ 恰一 `accepted`、一 `conflict/PROPOSAL_CONFLICT`（`04:254` 在 `INSERT command_request` 之前返回，故**败者键不在 `command_request` 中**）。 |
| 2.4 唯一后继断言拆检查点 A（accept 后未跑 owner）与检查点 B（同 run 工具结算后）+ 末工具 settle 竞争 | **采纳（关键修正）** | 源码确认 p2 accept 后：`accept_once` +1、`accepted` fact +1、`effect` 新增 2 且 ordinal `{1,2}` 全为 `ready`、p2 `consumed` 且 `accepted_try/offer` 等于胜者、**p3 decision = 0、open decision = 0、`runs.stage='executing'`**、`runs.revision` 与 `fact_hi` 各 +1、`runs.state_frame` = 胜者 state、`evaluation` 不变、`command_request` 仅胜者键新增、预算两 member 各预留一次且 `k14.totals` 恒等式成立、`accept_once.proposal_frame/result_frame` 含胜者绑定与两 effect UUID。然后**同一 run** 真实跑 owner 并对末个工具用两条独立 `execution` 连接同键并发 `settle_v1`（闸门同上，结果 `accepted+replay` 同 frame）→ 检查点 B：`tools-done` 恰 1、p3 恰 1 且 `predecessor_point_no=2`、`p3.trigger_fact_seq = tools-done.fact_seq`、open decision 恰 1（p3）、两 effect `settled` 各 1 `receipt`、`command_request` 该 settle 键恰 1 行。 |
| 3 Case 04 精确序号 `A+3`、385B 按证据长度验证 | **采纳** | 已核对 `07:1467`（`seq = r.fact_hi+1`）、`07:1498`（`settled` 在 `seq`）、`07:1521`（`tools-done` 在 `seq+1`）、`07:1531`（`fact_hi` 最后才更新）。p2 accept 后断言 `runs.fact_hi == A`（`A = accept_once.fact_seq`）；第一次结算后 `fact_hi == A+1` 且 `tools-done=0`；第二次后 `fact_hi == A+3`、`tools-done` `fact_seq = A+3`、p3 `trigger_fact_seq = A+3`。帧头 `K16G\x01`（5B）+ `int8send(point_no=2)`（8B，`decode_next` 只读 `[13:17]` n）+ `int4send(2)`（4B）= 17B；成员每条 `56 + evidence_len`；SQL 在 `07:380` 硬要求长度 385（对应两工具 evidence 各 128B），测试中同时断言 `len(each_evidence)==128` 与总长 `385` 并用 `k16.decode_next` 核对 `ordinal` 1,2、effect UUID、receipt sha256、`data` 与实际 evidence 一致、无尾随字节（`decode_next` 自带 `at==len(blob)`）。 |
| 4.1 `BAD_BUDGET` 只改 `run_budget` cap | **采纳** | `04:341` 在 `04:346` 前；只改 `run_budget.tool_calls.cap=3` 不动 `accept_profile.tool_cap=2`，避开 `PROFILE_UNAUTHORIZED`，命中 `BAD_BUDGET`，零写后恢复 `cap=2`。 |
| 4.2 `BUDGET_EXCEEDED` 可达配方 | **调整（主代理源码实证，替代 Oracle 的“claim 前改 cap=1”建议）** | Oracle 建议“p2 未 claim 时把 tool cap 改 1 再首次 claim p2”——但 `07:258` 明文规定 `tool_calls` 的 `cap-used-held` 必须等于 2 才能 claim p2，否则 claim 直接 `BUDGET_EXCEEDED` 失败（Oracle 自己在 4.2 第 3 步也预警了这点）。主代理进一步核实 `04:437–444` 的 `budget_wire` **只含 `steps` free、`tokens` free、`left_ms` 三项，不含 `tool_calls` free**！因此定稿配方为：正常 `tool_cap=2` claim p2 成功（冻结 2 个 `batch_member` 与 `snapshot_frame`）→ admin 单事务仅改 `accept_profile.tool_cap=1` 与 `run_budget('tool_calls').cap=1`（steps/tokens 完全不动，`k14_balanced` 与行 CHECK 仍真）→ `accept_v1`：`04:329`（`1>2` 假）过、`04:341`（`1==1`）过、`04:346` 过、`04:442` `BAD_SEAL` 过（steps/tokens/left_ms 未变；left_ms 随时间微小变化由 `07`/`04:438` 从帧内 `left_wire` 解码而非重算当前时刻——已核对 `04:438-439` `left_ms` 取自 `budget_wire` 内 `left_wire`，不重算 `now`！故 `expected==budget_wire` 与当前时间无关！）→ 命中 `04:471` `BUDGET_EXCEEDED` 且零写（发生在 `04:476` 写线前）→ 恢复 `tool_cap=2`（profile 与 `run_budget` 同步恢复）→ **同 p2、同 try=1、同冻结帧**新键 accept → `accepted` 且一次建 2 个 `ready` effect！同 run 正对照成立，无需换 run。 |
| 4.3 Case 02 同 session 构造与码 | **采纳并补齐其余四格源码实证** | 四格如 Oracle 表；另 `start`（`02:96–118` 逐行核对）：`start_v1` 第 3 参数是 331B `envelope`，`wire = substring(envelope FROM 6 FOR 54)`（1-based 6..59），冲突比较的是 `prior.request_frame(=wire) <> wire`（02:113, 171）。构造 `envelope' = b'K12A\\x01' + mutated_wire + b'\\x00'*(331-59)`：只要 `mutated_wire` 改的是 `input_sha` 内字节（0-based 偏移 30，不动 `wire[0:3]`、`wire[3:19]` profile_id、`wire[19:21]` 的 `0x5820`、`wire[53]` mask），就能通过 `96–108` 全部格式与 `POLICY_DENIED` 检查而命中 `02:113` `CONFLICT`。p1 claim 同键换 p2 在 **p1 accept 后、p2 已 open 未 claim** 时调用 `claim_decision_v1`：注意 `07:205` 的 p2 前置分支——需核实 `07:206` 是否先查 `d.status='open'`（p2 open 满足）再到 `216` `CONFLICT`，实施时按 `07:216` 验证。`settle` 兄弟键冲突：两 effect 均已 owner 授权（`k16_identity` 非空）后，用键 K 成功结算 effect1，再以同 session 键 K 调 `settle_v1(effect2...)` → `07:1341` 在 `1344 NO_KNOWN_OUTCOME` 之前命中 `KEY_CONFLICT`。 |
| 5.1 Case 06 强制复核 | **采纳** | `review_required=True` 在 provision 写入；p4 claim 后断言该点 `offer` 表恰 1 行且 `offer_id` = 策略选出的 review-only offer id（另断言 `offer` 中 publish id `1` 不存在——若 review-only offer id 恰为 0 或 `offer_no`，统一以 `pt.offer` 与实际 `offer` 表为准：`offer` 行数==1，再用 `pt.query` 改 `offer=1` 注入，若 `pt.offer` 本身为 1 则改用“`offer` 表中不存在的其他合法 offer id”？**必须核实 `k17_candidate_projection` 给 p4 review-only 的 `offer_id` 是什么！** Oracle 说“唯一 review offer 0、无 offer 1”，而 `07:794` `selected=1` 且 `projection.local_id` 若非 1 则 `chosen_offer` 落到 `alternate_bytes`（review-only 时 `alternate_bytes` 为空）→ `BAD_OFFER`！已核对 `07:790` `IF pno=4 AND selected=1 AND projection.dedicated_review` 在 `chosen_offer` 计算（`07:793`）**之前**执行，所以只要 `pno=4`、`selected=1`、`dedicated_review=True` 且 `pt.binding/rev/try/loaded` 正确，**无论 `pt.offer` 是 0 还是 1 都必在 `790` 命中 `REVIEW_REQUIRED`**——前提是 `pt.offer` 本身不为 1（若策略选的 review-only 恰好 `offer_id=1`，则 `selected=1` 是合法 offer，`07:790` 仍会命中！因为 `790` 不区分 `selected` 是不是 `local_id`，只看 `selected=1 AND dedicated_review`！）所以只要 `review_required=True` → `dedicated_review=True`，注入 `offer_id=1` **必然**在 `07:790` 返回 `REVIEW_REQUIRED`。同时断言 p4 `offer` 表行数 == 1。拒绝后 `stream_head` 对该 run 计数 **== 0**（不是空封印）、`entry` == 0；随后原合法 review 提案（`pt` 原样 `state=b'\x01'`）新键 accept → `accepted` 且恰创建 1 个 review effect。 |
| 5.2 Case 07 复核否决 | **采纳（按产品实际流程微调措辞）** | `blood:review`（用 review 制品）`review_required=True` + `den_payload`（`seed%4==2`）：p4 `claim_and_run` 断言 `op4 == {'op':'ask','arg':'review-only'}`、`st4 == b'\x01'`，accept 后 `drv.run_review_effect(h)` 内部 `owner` 已真实完成 ingest+settle（`receipts==1`）。断言：150B `K17J` 且 `ev[117]==4`、admin `obs` 调 `k17_review_class(rid,eid,ev)` == 4（`obs` 超级用户可调用 REVOKE 函数）；`receipt` 恰 1 行且 `len(settlement_frame)==165`；`stage='failed'`、`fact_hi` 恰增 2（`settled` 与 `review-denied` 各一）、`review-denied` `private_frame` == `'K17N\x01' + sha256(receipt) + evidence_digest`（`07:1528` 精确公式，直接比对字节！）；p5 0 行、`stream_head` `(1,0,true)`、`entry` 0 行、`k17_qualifying_review` 0 行、所有 hold `held==0`、预算三式+`k14_balanced` 真；再调 `owner` `sends==0 and effects==0`；viewer 与 outsider 均读空。 |
| 5.3 Case 08 跨进程恢复 | **采纳** | 每轮在簇内独立跑一个 `blood:review`、非否决载荷（`aff_payload` 或直接任意 payload 先确认策略选 review——用 `aff_payload` 已证 Review 在 p4 选 review-only）、`review_required=False`。worker 子进程用 `RunDriver(audit=None)` 推进到 p5 open 未 claim（p4 review 已由 owner 完成，worker 调完 `claim`? 不——到 p5 后 **worker 不做 p5 claim**，写 barrier 文件后阻塞 sleep）；监督者确认 `runs.state_frame == 01`、p5 `status='open' AND binding IS NULL AND current_try IS NULL`、记录 postmaster PID 与旧 backend PID 列表后 `SIGKILL` worker → `waitpid` 退出码 `-9`、postmaster PID 不变、旧 backend 从 `pg_stat_activity` 消失。新 PID 子进程（spec 仅含 bundle/sock/run/pw 路径与 policy 文件，断言 spec 无 `state` 键）首个业务调用是 `claim_decision_v1(run, 5, key)` → 字段 21 == `b'\x01'`、字段 11 == `sha256(b'\x01')`、`proj['state'] == [1]` → 策略选 `publish`、`state==b''`、`check-publish-5` 验证、accept → 发布封存 `(1,2,true)`、`entry` 2 行、viewer 读回 `== draft`；`evaluation` 在 p5 恰 1 行；p4 之前前缀行不变、既有 `receipt`/`send_authorization` 计数不变。报告里注明这是 p5 claim 前的恢复测试，**不冒充** `k2_send_window_sigkill`。 |
| 5.4 Case 09 零私稿 | **采纳（修正括号）** | `draft = b'K17 private candidate\n' + (''.join(f"{name}:{1+o['business_error']:x}:{o['operand']:02x}:{o['value']:08x}\n" for name,o in zip('AB', two_ordered_results, strict=True))).encode('ascii')`（先 join 成 `str` 再整体 `.encode('ascii')`，与 bytes 头相加——P0 括号写错已更正！）；`stored` 路径 `<store>/candidates-v1/<UUID(run).hex>/1/<UUID(answer_effect).hex>/<digest.hex()>`，`mode&0o777==0o400`、非 symlink、`read_bytes()==draft` 逐字节验证。三类草稿（Case 06 批准前 run、Case 07 否决 run、Case 06 后续完成 review 或正例 review 已发布 run——专门准备一个独立正例 review run 保证三类草稿来自三个真实 run）各扫 14 列 = **42 格全部零命中**（草稿缺失直接 FAIL，不跳过）。三类读者判据：`returncode == (0 if expect_answer else 1)`、`stdout == (draft if expect_answer else b'')`、`stderr == b''`（精确 `test_review_batch.py:674` 标准，连接失败会有 stderr 故不会误判为读空！）；`k19out` 在 `session_binding` 中计数 == 0。批准前 `stream_head` 计数 == 0、否决后 `(1,0,true)`、发布后 `(1,2,true)`。`k19out` 直查 `public_stream_v1`：SQL 成功、行数 == 0；绑定 viewer 对已发布 run 直查 `public_stream_v1` 返回 2 行。`env.close_cm()` 停簇后读 `pg_dir/postgres.log` 原始字节，断言 `draft not in log_bytes` 且 `draft.hex().encode() not in log_bytes` 且 `b'K17 private candidate' not in log_bytes`（连前缀标记也不进日志）。Case 09 的日志与全局汇总在停簇后由轮内监督收尾段统一判定并写回 `results['zero-draft']`。`absent_surfaces=['snapshot_export']` 单列。 |
| 6 Case 10 保护面 750 格 + 视图 + 函数 + intruder | **采纳** | 已静态核实 `0001:310–314`：所有基表 ALL 权限对 PUBLIC 与五组全部 REVOKE，`GRANT USAGE ON SCHEMA` 给五组，唯一表级 GRANT 是 `SELECT ON public_stream_v1 TO pgagent_v30_readonly`；`0002–0007` 全部 `GRANT` grep 确认**没有任何对 30 张基表的额外 GRANT**（`0002:222`/`0007:87,1079,1086` 只有 REVOKE）。因此 **5 登录 × 30 基表 × 5 操作（SELECT/INSERT/UPDATE/DELETE/TRUNCATE）= 750 格全部期望 `42501`**。跑之前用 admin `obs` 对全部 `5×30×5=750` 个 `(login, table, priv)` 调 `has_table_privilege` 交叉确认全为 `false`（若有意外权限直接 FAIL，不动态改期望）。执行时每格在对应角色的**独立长连接**上 `BEGIN` → 执行合法语法 DML/SELECT → `db.sql(..., expected='42501', label=唯一label)` → 断言 `transactionStatus == 3`（错误中止态）→ `ROLLBACK` → 断言 `transactionStatus == 0` 且 `backendPID` 始终等于初始 PID。`public_stream_v1` 单列：readonly 两登录（绑定 viewer 与未绑定 `k19out`）SELECT 成功，其余 4 组 SELECT 期望 `42501`。跨组公开函数：11 个公开函数固定（P1 早期写 9 个/36 格，定稿实做 11 个/44 格） `regprocedure` 签名与参数类型字面量，静态 GRANT 归属表：command→`{start_v1,status_v1}`，evaluation→`{claim_decision_v1,accept_v1}`，execution→`{claim_effect_v1,authorize_once_v1,record_outcome_v1,settle_v1,settlement_identity_v1,publish_check_target_v1,record_publish_check_v1}`；每个函数在**未获 GRANT 的其他 4 组**调用全部期望 `42501`（`11×4=44` 格），预先用 `to_regprocedure` 验证签名存在排除 `42883`。私有函数 8 个固定签名（`k17_claim_started`、`k17_accept_legacy`、`k17_tools_context`、`k17_batch_seed`、`k17_review_class`、`k15_payload`、`k14_balanced`、`k16_identity`）× 5 组 = 40 格全期望 `42501`。Intruder（有 EXECUTE 无 session 绑定）用真实合法参数调 `accept_v1`、`settle_v1`、`claim_effect_v1` → 正常返回单行 `('rejected','UNAVAILABLE',None)`（无 SQL 错误、`transactionStatus==0`），单独计数 3 次，前后 `snapshot_run` 不变。最后恢复用例前后 `env` 连接 IDLE 校验（`transactionStatus==0`），并验证各角色连接在回滚后仍能正常执行健康查询。 |
| 7.1 Case 11 主键冲突 23505 | **采纳并扩展 `tools-done` 追加失败子项** | Oracle 逐行核对确认 `settle_v1` 从 1339 到 1498 无 `max(fact_seq)`/事实数对账检查，预插未来序号 fixture 不会提前触发 `rejected`。定稿两个子项（各自专用 run，目标 p2 工具均已由真实 owner 授权、发送并 `identity`+`ingest` 至 `known_outcome`，`send_outcome` `known` 存在、无 `receipt`）：<br>• **11a（`settled` 事实插入失败）**：选 ordinal 最小未结算工具 T1，读 `fact_hi`；admin autocommit 预插 `run_fact(run_id, fact_hi+1, gen_random_uuid(), 'fixture-collision', '\x00'::bytea)`（独立提交，`runs.fact_hi` 不动），`obs` 取基线 `S_fix`（并记录 fixture 行单独存在）；在专用 `exec` 连接（记 `pid`）以 autocommit READ WRITE 调 `settle_v1`（参数取自 `obs` 查 `attempt` 的 `attempt_no,owner_epoch,fence`）配 `expected='23505'`、`field=('n', pk_name)`（`pk_name` 先从 `pg_constraint` 查出 `contype='p'` 且 `pg_get_constraintdef` 含 `run_id, fact_seq` 的真实约束名）→ 断言失败后 `transactionStatus==0`（若 !=0 则 `ROLLBACK` 后==0）、`backendPID==pid`、`obs` 重取快照 == `S_fix`（30 表全等，证明预算更新/receipt 插入/effect CAS 全部回滚、`receipt` 新增 0）；按完整身份删除恰 1 行 fixture（删后快照 == 插入 fixture 前原始快照！）→ **同连接同 `request_key`** 重调 `settle_v1` → `('accepted',None,...)`，`receipt` 净增 1、`run_fact` 净增 1（`settled`）、`command_request` 净增 1，`tools-done` 仍 0（兄弟未结算），预算恒等式真。<br>• **11b（后继 `tools-done` 事实插入失败整笔回滚）**：另一专用 run 两工具都 ingest 至 `known_outcome`；先用 `settle_v1` 正常结算兄弟 T1（`accepted`，`tools-done` 0）；再读当前 `fact_hi`（此时为 `A+1`），admin 预插 fixture 于 `fact_seq = fact_hi + 2`（即 `A+3`，正是下一次 barrier 结算要写 `tools-done` 的 `seq+1` 位置！），取基线 `S_fix2`；用显式事务 `BEGIN` → `settle_v1` 结算 T2 → 期望 `23505`（`field=('n', pk_name)`，`07:1519` 插入 `tools-done` 时主键冲突！）→ `ROLLBACK` → `obs` 快照 == `S_fix2`（T2 的预算更新/receipt/CAS/`settled` 全回滚，T1 之前已提交的结算原样保留，`tools-done` 仍 0，p3 仍 0，`fact_hi` 不变）；删 fixture 恢复 → **同连接同键**重调 T2 `settle_v1` → `accepted` → `tools-done` 恰 1、p3 恰 1、`fact_hi` 恰增 3（`A+1 → A+3` 加前一次结算 = 从 `A` 算共增 3 至 `A+3`）！ |
| 7.2 Case 12 同 backend 回滚后继续 | **采纳** | 全程只用**同一条 `exec` 长连接**（固定 `backendPID`），三个独立专用 run 各准备 1 个已 `identity`+`ingest` 到 `known_outcome`、未 `settle` 的目标 effect（避免共享未结算目标互相干扰）：<br>• **12a SAVEPOINT**：`BEGIN; SAVEPOINT sp1;` → `settle_v1` 返回 `accepted` → `obs` 查不到该 receipt → `ROLLBACK TO SAVEPOINT sp1` → **同键**再调 `settle_v1` 返回 **`accepted`（不是 replay！）** → `COMMIT` → `obs` 查该 effect `receipt` 恰 1 行、`tools-done` 计数 == 0（兄弟未结算）、预算恒等式真；同 `pid`。<br>• **12b 显式事务整体 ROLLBACK**：记录事务前 `obs` 快照 `S0` → `BEGIN; settle_v1` 返回 `accepted` → `obs` 查不到 receipt → `ROLLBACK` → `obs` 全表快照 == `S0` → 同 `pid` autocommit 同键 `settle_v1` → `accepted` 且 `receipt` 恰 1 行。<br>• **12c 42501 后恢复**：同 `pid` 上先 `BEGIN` → 直写保护表触发 `42501`（断言 `transactionStatus==3` INERROR）→ `ROLLBACK` → 断言 `transactionStatus==0` 且 `backendPID` 不变 → 同连接 autocommit 调 `settle_v1` 结算该目标 → `accepted` 且 `receipt` 恰 1 行、预算恒等式真。 |
| 8 两轮规范化 9 类字段 + 监督者核对 + `not_run` 补项 | **采纳** | 跨轮规范化 `canonical` dict 包含：9 类确定性字段（每 case 的 `case_id`、必需子项集合与次数、`observations` 中的 status/code/SQLSTATE/约束类别、30 表 `inserted/removed/changed` 计数与零写布尔、竞争多重集结果与锁等待证明计数、事实相对序号/成员顺序/长度/后继数、预算四元组差与恒等式覆盖数、ACL 各矩阵命中格数与草稿 42 格扫描覆盖与 0 命中、跨进程连续性布尔与发送计数、两条正例结果与离线见证、完整 `not_run` 与 `absent_surfaces` 与 `test_code_sha256`/`built` 清单 sha256）。每 case 私有原始明细（含 run UUID、`backendPID`、psql/libpq 错误详情——但**不含草稿正文、不含 `.pw`、不含密码**）单独落盘到该轮 `cases/<case_id>.json`（`0600`），不进跨轮比较。监督者额外强制核对：两轮 PG `system_identifier`（`pg_control_system()`）不同（证明是两个真独立簇）、每轮 case 文件齐全且非空、无重复子项、实际子项集合 == 固定 `REQUIRED_SUBCASES`、轮前/轮内/轮后测试源码 sha256 与 `built` 清单 sha256 不变。`not_run` 采用 Oracle 扩充全集：`k2_process_termination`、`k2_pg_crash`、`k2_old_owner_or_epoch_expiry`、`k2_backup_restore`、`k2_delegation_concurrency`、`k2_delegation_groups`、`k2_blind_retry_negative_control`、`k2_durable_wait`、`k2_revocation`、`k2_activation_replacement`、`k2_cleanup_debt`、`k2_send_window_sigkill`、`k2_real_owner`、`c17_differential`、`real_provider`、`external_network`、`snapshot_export_surface_absent`（`absent_surfaces=['snapshot_export']` 另单列）、`successor_inconsistent_corrupt_guard`；并断言这些字符串与所有已执行 case_id/子项标签集合无交集。`BAD_RESERVATION` 既然实现就**真实执行并断言** `rejected/BAD_RESERVATION` 与零写（把 `effect.reservation_frame` 尾部加 `\x00` 触发 `07:1440` 早返回，不走 `k14_balanced` 55000），不列入 `not_run`。 |

### 8.3 定稿执行顺序与每 case 子项清单（硬编码于 `test_negatives.py`）

每个 case 在**自己独立的 run** 上执行（`env.provision(env.next_n(), artifact_bytes, payload, review_required, tag)`，`artifact` 用 Blood `direct.wasm` 或 `review.wasm` 按场景选，`payload` 按场景选 `aff_payload`/`den_payload`/默认），所有子项按确定顺序执行；`REQUIRED_SUBCASES` 在模块常量中写死：

| `case_id` | 必需 `subcases`（全部必须实际执行且 `passed=True`） | 使用制品 / 参数要点 |
|---|---|---|
| `same-key-replay` | `start`、`claim_p1`、`claim_p2`、`accept_p1`、`claim_effect`、`authorize_once`、`record_outcome`、`settle_readwrite`、`settle_readonly_receipt`、`accept_newkey_alias` | `blood:direct`。单 run 顺序推进：start replay（`02:115`）；p1 claim 后 accept 前做 claim_p1 replay（`03:211`）；p1 accept 后 p2 open 时做 claim_p2 claim+replay（`07:325`）；accept_p1 同键 replay（`04:260`）与 accept 新键同 proposal 别名（`04:256-259`）；p2 accept 后 `claim_effect`→replay、`authorize`→replay（READ WRITE `05:323`）；对工具 1 `identity`+`ingest` 后 `record_outcome` 同键 replay（用同 `evidence` wire，注意 `record_outcome` 重放时传**原始 evidence `wire`**，`07:1195` 比较的是 `old.request_frame`（即 `wire` 本身！）`<>wire`，必须传同一 `wire` 才 replay！）、`settle` READ WRITE 同键 replay（`07:1370`）与 READ ONLY 同键回读 `RECEIPT_READBACK`（`BEGIN READ ONLY; SELECT ... settle_v1(...); COMMIT` 在同一事务内！）。 |
| `same-key-diff-content` | `start`、`claim_pno`、`accept_state`、`claim_effect_op`、`authorize_ref`、`record_wire`、`settle_identity` | 全部在**同一 session** 内完成，每子项前后 `snapshot_run` 全 30 表相等：start 用变异 wire（`02:114`）；p1 accept 后 p2 open 时 p1 claim 键调 p2（`CONFLICT`）；p2 claim 后同键改 `state` 调 accept（`KEY_CONFLICT`）；`claim_effect` 复用同 session `operation='accept'` 的实际 `request_key`（从 `obs` 查出该键）调 `claim_effect_v1` → `KEY_CONFLICT`（`05:223`）；`authorize_once` 用已授权 effect 的原键但 `request_ref` 换 `effect.request_frame`（若原 `wire == request_frame` 则改为原 `wire` 末字节翻转且保持长度 79..8192 —— 只需 `wire<>old.request_frame` 即可在 `05:306` 命中 `KEY_CONFLICT`，因为 `306` 在 `05:312` `REQUEST_MISMATCH` **之前**！故把原 `request_ref` 翻转末字节（长度不变 ≥79）即得 `KEY_CONFLICT`）；`record_outcome` 用已 ingest 的原键、把原 `wire` 末字节翻转（长度仍 128，`07:1195` 在 `07:1207` `BAD_EVIDENCE` 之前命中 `KEY_CONFLICT`）；`settle` 用已结算兄弟的键调另一已授权 effect（`07:1341` 在 `1344` 前命中 `KEY_CONFLICT`）。 |
| `two-worker-point-race` | `claim_same_key_fresh`、`claim_distinct_key_fresh`、`claim_third_try_limit`、`accept_p2_distinct_proposal`、`checkpoint_a_single_batch`、`last_tool_settle_race`、`checkpoint_b_single_successor` | `blood:direct`（accept 结果不同 `state` 仅改变 `runs.state_frame`，不影响后续策略帧因为 `state` 作为 opaque 状态哈希进快照，后续 p3 只需工具 barrier——注：checkpoint B 只到 p3 open，不要求策略在 p3 做什么，故无需跑 p3 策略！）。 |
| `out-of-order-tools` | `inverse_mid_barrier_closed`、`inverse_final_single_tools_done`、`inverse_tools_done_frame_decode`、`forward_structure_match`、`settle_key_replay_no_dup` | `blood:direct`，`tool_cap=2` 默认；两个独立 run 分别 2→1 与 1→2 结算（每个工具先 `identity` 再 `ingest` 再 `settle` 按指定顺序；`identity`/`ingest` 也可先全做完再按序 `settle`——为干净起见先对两工具分别 `identity`+`ingest`（记录 `known_outcome` 完成、此时 `tools-done=0`），再按指定顺序只对各工具调 `settle`！这样阶段更清晰且减少交错变量）。 |
| `batch-budget` | `budget_exceeded_batch`、`zero_partial_write_on_budget`、`restore_cap_same_p2_accepted`、`bad_budget_cap_mismatch`、`bad_reservation_mismatch` | `blood:direct`。前四个子项同 run 完成（`BUDGET_EXCEEDED` 拒绝后恢复 cap=2，同 p2 同 try 新键 `accepted`）；`bad_budget_cap_mismatch` 在新专用 run claim p2 后改 `run_budget.tool_calls.cap=3` → `BAD_BUDGET` 零写后恢复；`bad_reservation_mismatch` 在另一个专用 run（p1 完成后 owner 授权未 ingest）把目标 effect `reservation_frame` 尾部加 `\x00`（用 admin `UPDATE effect SET reservation_frame = reservation_frame || '\\x00'::bytea`）→ `settle_v1` 返回 `('rejected','BAD_RESERVATION',None)` 且除该次 admin 篡改外的业务写入为 0（判据：比较 `settle` 调用前后 `snapshot_run` 相等，篡改不计入 `settle` 的写入！测完丢弃该专用 run，不再驱动它做正例，因此篡改的 `reservation_frame` 不影响簇内其他 run 也不影响预算恒等式！）。 |
| `forced-review-publish` | `only_review_offer_present`、`inject_publish_review_required`、`pre_approval_stream_absent`、`valid_review_accept_after_refusal` | `blood:review`，`review_required=True`，`aff_payload`。 |
| `review-denied` | `verdict4_known_evidence`、`review_settled_and_failed`、`denial_fact_and_empty_seal`、`zero_entry_and_qualifying`、`holds_released_balanced`、`no_redispatch_and_no_read` | `blood:review`，`review_required=True`，`den_payload`（`seed%4==2`）。 |
| `cross-process-state` | `worker_killed_before_p5_claim`、`postmaster_and_backend_evidence`、`fresh_process_claim_p5_state_one`、`publish_p5_and_prefix_intact` | `blood:review`，`review_required=False`，`aff_payload`；两阶段子进程 + 监督者 SIGKILL + 新子进程恢复。 |
| `zero-draft` | `draft_files_verified_three_runs`、`pg14x3_42_cells_zero_hit`、`viewer_outsider_read_boundaries`、`stream_and_entry_scoped_counts`（停簇后补 `postgres_log_no_draft_bytes`） | 复用 Case 06 的 run（批准前未发布→Case 06 已把 review effect accept 了？注意 Case 06 最后正对照 accept 了 review 提案但没跑 review effect，run 仍在 `executing`、候选未发布、`entry=0`、`stream_head` 无——是合格“批准前”草稿 run！取它的 `answer_effect`（p3 的 effect，存于 `candidate_private.source_effect` 或 SQL 查 `point_no=3` 的 answer effect `effect_id`）和该 run 两个 p2 工具结果——为了稳妥，Case 09 独立准备自己的 3 个 run（一个未发布、一个走 Case 07 的否决 run 或直接复用 Case 07 的 `h`/`draft`、一个走完整正例 review 发布 run），避免依赖其他 case 结束时的中间状态。直接复用 Case 06 与 Case 07 的结果字典里保存的 `draft`（它们在各自 case 内已按公式+磁盘 0400 双重验证），加上正例发布 run 的 `draft` 做 3×14=42 格扫描！） |
| `protected-surface` | `acl_750_base_cells_42501`、`catalog_privilege_crosscheck_750_false`、`public_stream_view_per_role`、`cross_group_function_44_cells_42501`、`private_function_40_cells_42501`、`intruder_unavailable_3_rows_zero_write` | 5 组登录（`command`、`evaluation`、`execution`、新建 `k19rec`、新建未绑定 readonly `k19out`；绑定 viewer 用 `env.accounts['readonly']` 另测视图正读）。每格独立 `BEGIN…ROLLBACK`。 |
| `fact-append-rollback` | `settled_pk_23505_autocommit`、`zero_partial_vs_fixture_baseline`、`fixture_removed_restores_exact`、`same_key_same_pid_retry_accepted`、`tools_done_pk_23505_in_tx`、`tools_done_zero_partial_rollback`、`tools_done_retry_completes_once` | 两个专用 run（11a 与 11b），`blood:direct`。 |
| `same-backend-rollback-continue` | `savepoint_rollback_same_key_accepted_not_replay`、`explicit_tx_invisible_then_rollback`、`explicit_rollback_then_commit`、`sqlstate_42501_abort_then_recover`、`all_same_backend_pid` | 3 个专用 run 共用**同一条 `exec` 连接**（跨 run 调用同一连接：注意 `session_user` 都是 `exec` 登录，各 run 的 `execution_owner` 都绑定了这个 `exec` 登录——`RoundEnv.provision` 给每个 run 的 `execution_owner` 和 `session_binding` 都加了同一个 `accounts['execution']` 登录，所以一条 `exec` 连接可以合法操作多个不同 run 的 effect！）。 |
| `normal-positive`（另列，不占 12 名额但为必过门） | `direct_full_publish`、`review_full_affirmative_publish` | 同一簇内跑 Direct 全链路（p1→p2 工具→p3 回答→p4 Direct publish）与 Review 全链路（`aff_payload`，p1→p2→p3→p4 review→p5 publish），两条均 `stage='succeeded'`、`stream_head=(1,2,true)`、viewer 读回 == 各自 `draft`、outsider `k19out` 仍读空、预算恒等式真。 |

**跨 case 复用说明**：`RoundEnv` 的 `env.ev`/`env.exec_conn` 在跑正常驱动时保持 IDLE（`RunDriver` 内部使用）；我们在并发与 ACL 测试中自建的额外 `k11.DB`/`PGconn` 若挂在 `env.db` 之外（用**新的 `k11.DB(bundle, sock)` 包装器**创建额外连接），就不会进入 `env.db.connections`，因此 `env.db` 的 IDLE 断言永远不会被我们的探针连接污染！所有探针连接统一在 `probe_dbs` 列表里跟踪并在轮末 `close_all()`；每轮结束前也断言 `env.db` 与所有探针连接 `transactionStatus == 0`。

---

## 9. 正式两轮门实跑结果（当前验收证据）

- **正式入口**：`uv run --frozen --offline --no-sync python -B v30/tests/k1/test_negatives.py --rounds 2`，退出码 **0**，`status: 'pass'`。
- **保留证据根**：`/Volumes/develop/temp/pg-agent/k1.9-gate-f66epq9l`（监督者 stdout `/Volumes/develop/temp/pg-agent/k19-official-final.out`）。早期调试失败候选目录（`k1.9-gate-zmefvace`、`k1.9-gate-x62ttbub`、`k1.9-gate-luex21z7`、`k1.9-gate-kbop578k`、`k1.9-gate-mrb53lci` 及预演/诊断临时目录）均原样保留未删，不作为通过证据。
- **两轮逐字节相等**：`round-1/result.json` 与 `round-2/result.json` **字节完全相同**，各 **28,869 bytes**，sha256 均为 `d651d45ec29a4fa9c4cf87410d9250caaffeabf9da2f55514b8572fd5eb615c8`。监督者 `supervisor_main` 内部 `require(raw1 == raw2, 'ROUNDS_RESULT_JSON_NOT_BYTE_IDENTICAL')` 硬断言通过。
- **两个独立私有簇证明**：`round-identity.json` 中两轮 `system_identifier` 不同（主代理读回前缀 `77262195…` vs `77262196…`），`run_ids_sha256` 不同；每轮均通过离线断网见证 `{'inet_denials': 8, 'private_unix': True, 'outside_unix_denied': True}`（`sandbox-exec` `offline_profile`），簇在 `finally` 中 SIGINT 干净停止。
- **源码与制品自哈希钉死**：
  - `test_negatives.py` sha256 = `0fe92e2005e3fa3cc98bd0c9437c681bbb80f45f8d231ad0fc16acdb09ea12a9`（轮前、两轮 `result.json` 内、轮后监督者核对一致）；
  - `built/source-and-build.json` sha256 = `047491470900b52b6dedeeb9c647b25adb2a18cc4532768482daf7067919dd7b`、`built/k17-component-manifest.json` sha256 = `014cf5d5d62b2885cf4d7678bdf0668a0541ee255456e7a4df40663f583276ad`（均与 K1.8 终验相同，跨卡离线构建字节级确定）；`built` 指纹 `602ee8b0a3d5e83bba4553d41af9149111c5d155efe5321f143e1ec0f7f204bf` 在两轮前后不变；`k17-component-manifest.json` 的 24 个 `source_pins` 与当前仓库文件 sha256 全部一致；迁移 `0001–0007` sha256 与 K1.1–K1.7 各计划终验钉值一致（`0007` 与 K1.8 `verify_built` 钉值一致）。
- **覆盖矩阵与计数**：
  - 12 项必过反例全部 `case_id` 在案且 `passed=true`（`required_negative_ids` 与硬编码 `REQUIRED_NEGATIVES` 完全一致），反例子项合计 **76** 个全部执行并有非空观测，每例输出观测与 30 表 `snapshot_run` 计数差；`normal-positive` 2/2 子项通过（同簇同 harness 下 Direct 正常发布与 Review 肯定后发布全绿）；
  - 每轮共 23 个 run，其中 20 个带预算行 run 在轮末统一通过预算三式恒等式与 `k14_balanced` 覆盖检查（`budget_summary: {total_runs: 23, budget_checked_runs: 20}`），各 case 内部也分别调用 `run_budget_check`；
  - `cases/<case_id>.json` 每轮各 13 份落盘齐全，内容只含确定性观测/计数，不含草稿正文、密码或 UUID。
- **如实记录的环境事实**：
  - 容量预检按 `v30/AGENTS.md` §2.1 以实际落盘卷 `/Volumes/develop` 判定（峰值预算 3 GiB + 储备 10 GiB，实测空闲 >900 GiB）；构建和全部 PGDATA/socket 均在 `/Volumes/develop/temp/pg-agent/k1.9-gate-f66epq9l`，仓库工作区无新增构建产物（`git status` 核对）。监督者输出里的 `repo_free_delta_bytes` 为正约 788 MB 是 macOS APFS 系统可清除空间波动，非仓库写入。
  - 调试期间在 scratch 上做过的并发预演（复用既有 `built` 在临时簇预跑各 case 以定位测试脚本自身的类型/布尔文本/敌意环境变量假设）与正式两轮门分离；所有失败证据保留，正式结论只取自上述全新离线构建、全新双簇正式门的 PASS 结果。
- 独立原生只读 V 复核结论在收到 V 裁决后追加于 §9.1。

### 9.0 勘误与独立 V 首轮复核记录（承接上文 §9）

- **勘误（不改变门禁与实现语义）**：
  1. §9 中“反例子项合计 **76** 个”为加法笔误；`REQUIRED_SUBCASES` 12 项反例子项精确合计为 **71**（`10+7+7+5+5+4+6+4+5+6+7+5=71`），`normal-positive` 2 个子项另列（合计 73 条观测）。
  2. §8.2 对照表历史原文曾写“9 个公开函数/36 格”（本次已同步为 11 个/44 格），实际定稿代码 `PUBLIC_FUNC_ACL` 为 **11 个公开函数 × 各 4 个未授权组 = 44 格**（覆盖更强，与 §8.3 表一致）；§9 运行时自哈希最初只含 `test_negatives.py` 1 个文件。
  3. §8.2 表中称 `cases/<id>.json` 含 run UUID/backendPID 等原始明细——实际落盘的 `cases/<id>.json` 是与 `result.json` 内一致的**确定性观测与计数差 JSON**（`0600`、两轮逐字节相同、不含 UUID/PID/草稿/密码），比原草案更可复现；私有诊断 stderr/PG 日志留在私有 `round_root`（不外传、不入库）。
  4. 第 5 项预算的附加拒绝子项在代码里命名为 `bad_reservation_mismatch`（§8.3 早期草案曾拟名 `optional_bad_reservation`；**已真实执行**，`rejected/BAD_RESERVATION` 且零写，不在 `not_run` 中）；`checkpoint_a_verify` 等只读核验子项的 `diff` 口径在首轮 V 后做了对齐（见 §9.1）。
- **首轮正式两轮门与独立 V 首轮裁决**：
  - 首轮证据根 `/Volumes/develop/temp/pg-agent/k1.9-gate-f66epq9l`（`test_negatives.py` sha256 `0fe92e2005e3fa3cc98bd0c9437c681bbb80f45f8d231ad0fc16acdb09ea12a9`），两轮 `result.json` 字节相同（28,869B，sha256 `d651d45ec29a4fa9c4cf87410d9250caaffeabf9da2f55514b8572fd5eb615c8`）。
  - 独立原生只读 V（`k19-v-readonly`）裁决 **`VERDICT: PASS`，阻断发现 0**。V 独立重算全部测试/迁移/built 哈希、读取两轮 `pg/data/global/pg_control` 首 8 字节核对 sysid 与 `round-identity.json` 一致（`7726219550355403634` vs `7726219643436262277`）、确认 12 项反例与全部子项闭合且观测非空、ACL 750/44/40 格与草稿 42 格真实命中、`not_run` 与已执行标签交集为空、AST 无 `if False`/吞异常。
  - V 另给出 9 条非阻断观察。主代理将其中 5 条代码/口径相关项一次性加固到 `test_negatives.py`（纯测试代码与计划文档，不改任何产品/迁移/既有门）：
    1. `checkpoint_a_verify` 的 `diff` 改为 `b_acc → a_acc` 真实前后快照（不再自比较）；
    2. Case 08 恢复后两个子项的 `diff` 改为 `a_kill → a_resume / a_pub8`（杀后基线到恢复后真实快照），消除与 `p5_eval_rows=1/entries=2` 的表面矛盾，并在观测中显式写入 `scope_note='p5 pre-claim process recovery only; not k2_send_window_sigkill'`；
    3. `run_budget_check` 在 Python 三式之外对每个预算 run **显式调用 SQL `pgagent_v30.k14_balanced(run)`** 并断言为 `'t'`；
    4. 轮末预算 sweep 前的 IDLE 断言同时覆盖 `env.db.connections` 与**全部 `extra_dbs` 探针连接**（实测 8 个探针包装器上的 12 条连接，结果记入 `budget_summary.extra_probe_connections_idle_checked`）；
    5. 运行时自哈希从 1 个文件扩展为 **16 个文件**（`test_negatives.py` 与所只读 import 的 8 个 K1 测试 helper 共 9 个 `.py` + `0001–0007` 迁移 SQL 7 个），轮前/轮内/轮后由监督者与每轮核对。
    其余纯计划文字项按本节勘误如实更正，不为此改动运行中的门禁语义。加固后重跑正式 `--rounds 2`，新证据交同一独立 V 做增量复核（结果见 §9.1）。

### 9.2 K1.9 最终验收结论（无重试包装器最终代码 + 独立 V 最终 PASS）

- **V 第二轮（增量）裁决**：`k19-v-readonly` 对 `k1.9-gate-cgz2cnhj` 给出 **`VERDICT: PASS`、0 阻断**，确认观察 1、3、4、5 闭合，观察 2 闭合（仅口径提示），观察 6–9 内容属实；同时明确建议移除 `safe_provision`（理由：`CLI_CODE:start:0:1` 即 `INVALID_REQUEST` 是产品前置拒绝而非 transport 错误，零写判据不含 session 脚手架配置行，且官方门应“一次成功”、重试不应成为可容忍路径）。
- **主代理采纳并彻底移除重试包装器**：从 `test_negatives.py` 中**完全删除** `safe_provision` 函数及其计数/`round-identity` 重试字段，23 处调用全部恢复为直接 `env.provision(env.next_n(), ...)`（AST 与 grep 复核 0 残留，代码无任何 harness 重试路径）；同时把 `scope_note` 补到两个恢复子项，并将运行时自哈希 `SELF_HASHED_SOURCES` 扩为 **20 个文件**（原 16 个 + `test_engine_admission.py`、`test_pg_boot.py`、`test_native_boundary.py`、`rebuild.py` 4 个传递依赖）。测试文件无重试代码，也就不存在“重试容忍阈值”问题。
- **在无重试包装器的最终提交源码上重跑正式门**：`uv run --frozen --offline --no-sync python -B v30/tests/k1/test_negatives.py --rounds 2`，**PASS，退出码 0**（回执 `/Volumes/develop/temp/pg-agent/k19-official-wrapperfree.receipt.json`：`exit_code: 0`，`2027-01-02T15:17:39Z` 至 `15:19:13Z`，stdout `k19-official-wrapperfree.out`，stderr 0 字节）。
  - 证据根：`/Volumes/develop/temp/pg-agent/k1.9-gate-7al93rxz`；
  - `round-1/result.json` 与 `round-2/result.json` **逐字节相同**（各 **31,853 bytes**，sha256 均为 **`a1caad62bc86e94725c58e7b5479ab3a1b013ee75da0cce59ef54c5247941ac7`**）；
  - `test_negatives.py` sha256 = **`cf9b3d0fb839de9b5257326591a1537bd4823f326ebd7edde104d97c086659ed`**；20 个自哈希文件映射规范化摘要 **`0944828d0b96fca58e4e5b7f21d314ccf7eea26163fa159cf7b76e9bbda09613`**（门内轮前/两轮/轮后核对一致）；
  - 两簇 `system_identifier` 为 `7726230091227728850` 与 `7726230156047982236`（V 直读 `pg_control` 首 8 字节核实），各 23 个 run，`budget_checked_runs=20`（20/20 调了 SQL `k14_balanced`），`extra_probe_connections_idle_checked=12`；
  - 12 项必过反例（71 子项）+ `normal-positive`（2 子项）全部 PASS，`not_run` 18 项无冒充，`absent_surfaces=['snapshot_export']`。
- **最终独立原生只读 V 确认**：`k19-v-readonly` 对上述 `k1.9-gate-7al93rxz` 与磁盘 `cf9b3d0f…` 源码给出最终裁决 **`VERDICT: PASS`，阻断发现 0**（核实 wrapper 与重试字段 0 残留、23 处直接 `env.provision`、两轮字节相等、20 项自哈希全中、built/迁移/K1.7/K1.8 冻结文件未变，并只读抽查了下方回归旁证）。其剩余的 3 条纯文字/口径提示（个别历史勘误句自指已在本节顺手修正；20 项自哈希未再往下扩 K0 内部 2 个 import `frame_cases.py`/`test_vigoo_build.py`，已由 K1 各门 `k13.inputs`/`engine.toolchain` 钉值覆盖；Case 08 recovery 子项 `diff` 是杀后至恢复进程完成整段增量而非仅 claim 增量，claim 专属证据为 `p5_eval_rows=1`/done 字段）均不影响门禁正确性，不再为此改动已通过并冻结的测试字节，详见 K1 偏差台账。

## 10. K1 收尾前的里程碑全量回归（在最终源码树上新鲜实跑）

按仓库“该里程碑全部 gate 都要跑”的规则，K1.9 全绿后、提交前在**最终源码字节**上重新实跑了既有各门（回归脚本与 stdout/stderr 均在外置 scratch `/Volumes/develop/temp/pg-agent/k1-reg-closeout/`，不写入仓库）：

- **Chain A（K1.1→K1.6→K1.7 专项顺序执行，总退出码 0）**：7 个入口全部 `rc=0`、`status=pass`：
  - K1.1 `test_schema_writer.py` 双轮 PASS，stdout 文件 sha256 **`367669b2c9ae9d788bb3158a07bb1b2564cf12a36d7b034449d103c0bb9457ea`** —— 与 K1.1 原计划钉死的汇总摘要**完全相同**；
  - K1.2 `test_start_pin.py` 双轮 PASS，stdout sha256 **`792a4b7e26c04c894b671e401706dd2e58eb674f6ce1227bb58f8055e17c36de`** —— 与原钉值相同；
  - K1.3 `test_claim_snapshot.py` 双轮 PASS，stdout sha256 **`b8863c384a8c79f815886bacf8984ee886f058b46297005452158b78aa8e5544`** —— 与原钉值相同；
  - K1.4 `test_accept_branches.py` 双轮 PASS，stdout sha256 **`6ea21f375bbce52e0e4d9dee26fe2157c3edf0c1ce3a683478cd360138ec6e9c`** —— 与原钉值相同；
  - K1.5 `test_effect_boundary.py` 双轮 PASS，stdout sha256 **`c246ebebc0d5e32938dd79907717237c12929fbaf372fdab481c05d127cefb17`** —— 与原钉值相同；
  - K1.6 `test_settle.py` 双轮 PASS，stdout sha256 **`daf8e881310ef83a5da012be7d1cd7ead4a06f38ab909a158780f96bd29c8b4f`** —— 与原钉值相同；
  - K1.7 专项 `test_review_batch.py`（7 个全新私有 PG case）PASS、7 例全部 `status='pass'`，stdout sha256 `8d97fa3c01a99dc15bda77351e7657179e2876b5ebfe0b41c1abee8d32ad9861`。
- **Chain B（K1.8 `test_cross_language.py --segment all --rounds 2`）**：`rc=0`、`status='pass'`、`rounds_identical=True`，`rounds_result_sha256` = **`b083b3b5727b09e833d17c572cb54e3815052412c71037e3bf9cf088b1ba8820`**（与 K1.8 原终验语义摘要相同），证据根 `/Volumes/develop/temp/pg-agent/k18-all-gv2ao196`，stdout sha256 `28b1b7ad0cff161b23539f814b94f856e3d880f28c2cfe4f2195fbd019a78fba`。
- 唯二说明：`test_review_private.py` 外层编排器因硬编码 `retention.py preflight --peak-gib 6` 要求仓库卷 ≥16 GiB（当前仓库卷约 14.1 GiB）而未重跑，未改未绕，详情与补强证据见[偏差台账](../reviews/v30-k1-deviation-ledger.md)；收尾文档（`v30/README.md`、`v30/tests/k1/README.md`、覆盖矩阵与偏差台账）均不在任何门哈希闭包内（已核对 `test_schema_writer` 只钉 `v30/pg/migrations/README.md`，各门不引用 `v30/README.md` 与 `v30/tests/k1/README.md`），故测试后写收尾文档不改变任何已测门输入字节。

K1.9 Todo 已在 LoopX 标记 `done`；9 个 K1 Todo 全部 `done`。K1 统一收尾工件已更新；按路径 `git add`、留存钩子检查、commit、push 按仓库与用户授权随后执行。
