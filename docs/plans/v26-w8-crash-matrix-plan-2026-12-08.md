# v26 W8 Crash-Matrix Feasibility Spike: Deep Plan

日期：2026-12-08 · 状态：**DRAFT v3（已按 amended independent review 的剩余 B2/B5 修订，待 re-review）** · 性质：**spike-only 探索验证；不是生产实现、生产启用、合同升版、A11b、或 W8 release 批准**

修订来源：`docs/reviews/v26-w8-deep-plan-review-2026-12-08.md`（B1–B5）与 `docs/reviews/v26-w8-amended-deep-plan-review-2026-12-08.md`（剩余 B2/B5）。v3 将 W8W-06 限定为 `k=0..n-1` pre-commit consumption、W8W-07 限定为 `k=n` terminal prefix/close，并冻结 W8W-04、W8W-09a/b、W8W-10-m1..m3、W8W-11 的 exact fixture 引用、逐表计数/身份、audit-only 行与 final authoritative multiset。

---

## 0. 授权、非授权与硬性边界

### 0.1 授权来源

- Owner 明确授权：W8 Deep Plan 自主执行，独立技术 Review 通过后**自动进入 Orchestrate**，无 owner-review gate；只有真正的 scope/authority 阻塞才可停下来问。
- 主探索计划 `docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §5 将 W8 定义为 P5 的 A11a-lite crash matrix spike，前提是 W7 reviewed green —— 该前提已满足（§1.1）。

### 0.2 明确非授权（违反任一即越权）

- 不授权生产就绪 / 生产启用 / 任何 release 创建；
- 不授权 C1 / C4 / P0 / P1 任何命题的关闭声明；
- 不授权 acquisition/admission 矩阵（A11b 范围）；
- 不授权修改 W2–W7 任何历史证据、handoff、review、源码语义（只读引用）；
- 不授权修复 W3 五个 comparator 缺陷（那是 W3 自己的返工范围；W8 只不得引用 W3 green 作为权威）；
- 不授权真实 provider / 网络调用 / DuckDB / 新依赖安装 / 升级 wasmtime 或 PostgreSQL；
- 不授权 in-backend wasm executor 的任何声明 —— 该组件在任何线都不存在（见 §2.2 诚实替代声明）；
- 不授权删除或覆盖任何既有 run 证据；W8 自己崩溃的 run 永不复用 run id。

### 0.3 P5 命题与反证条件（权威复述）

- **Gate**：崩溃/恢复后系统只凭 PG 行重建；无重复效果；无丢失逆；`unknown` 不当失败处理、不自动重试。
- **反证**：任一崩溃窗口产生一个重复效果或丢失一个逆，P5 即被证伪。
- **最低证据**：至少一条正向观察 + 至少一条真实跑过的对抗向量；缺失证据必须显式记为 `missing` / `unknown`，不得隐藏。

---

## 1. 输入基线（精确到 run / hash / 文件）

### 1.1 W7 exact baseline

- final commit `3065513a28cff1dc0d2721db216aae41231af3a6`；authoritative run `w7-20261207T190913Z-92515x722662`；44/44；summary sha256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249`；handoff sha256 `fe9602a0…`；独立 review PASS（`docs/reviews/v26-w7-final-review-2026-12-08.md`）。
- W7 证明：fresh instance/无跨步状态、pin authority、atomic effect+receipt/replay、自包含 replay、invalid/budget/trap 后连接可用（W7 harness 意义下）、logical unknown-after-commit reconciliation（L08）、两语言 ABI。
- **W7 未证明**：真实 crash/kill 恢复、新连接后端崩溃恢复、真实 COMMIT-ack 丢失、post-commit retirement、inverse replay、host imports/WASI/callbacks/nesting、capability 传播、crash-complete evidence、生产集成、C1/C4、release、性能/RSS/平台/编译器声明。

### 1.2 关键架构事实（决定 W8 设计）

- W7 guest 在外部 `w7_observe` host 进程执行（`v26/w7/run_checks.py:506` batch），scratch PostgreSQL 在 guest 完成后才打开（`:516`）；SQL insert 事务在 `:132-168`。**W7 不存在「guest 执行期间的 DB 事务」**，Rust 侧 durable-commit callback 是 no-op（`v26/w7/src/chain.rs:555-559`）。
- W7 scratch schema（`v26/w7/sql/w7.sql`）：`w7_fiber_pin` / `w7_effect` / `w7_receipt` / 只读 `w7_replay` view；**inverse/retirement 机制显式缺席**（`:83`）。
- W7-L08 只是逻辑模拟：response 在 SQL commit 后被丢弃、按 execution_id 查询调和、观察 1 effect/1 receipt、`auto_retry_count=0`；没有真实 kill、没有真实 COMMIT-ack 丢失、没有新连接恢复。
- W3/W6/W7 **不存在任何 mid-execution SIGKILL 机制**：W3 用 `pg_cancel_backend`/SQLSTATE `57014`（graceful cancel），W6 是无 PG 的独立 wasmtime host，integration fault-injection seams 全部是 host-side pre-guest，无 mid-guest kill。
- SIGKILL 不可捕获：无 `PG_CATCH`、无 subtransaction rollback 事件、无 W3 event-ring drain。PostgreSQL 按 crash recovery 处理：未提交事务回滚，仅已提交行存活。**W3 式 same-PID/same-connection survival 按定义不可能成立，W8 不得沿用该语义。**

### 1.3 W4/W5 inverse/retirement 输入（spike fixture，非生产 schema）

- W4 `w4spike`：`fiber_registry`/`episode`/`effect_target`/`effect_journal`/`inverse_ledger`/`receipt_journal`/`acquire_intent`/`compensation_intent`；inverse 状态含 `pending/consumed/inverse_failed/compensated_unknown`。
- W5 `w5spike`：episode 状态仅 `Active/Unloading/Closed`；无 `Retired` 状态；有 `retire_requested`/`current_fencing_token`/`close_receipt_id`；inverse 状态仅 `pending/consumed/inverse_failed`；外部 unknown/failure 进入 `compensation_debt` 并阻塞 suffix/close；`compensated_unknown` 只是 fixture-owned degraded projection。
- **W5 锁序：authority `FOR UPDATE` → episode `FOR UPDATE` → inverse row `FOR UPDATE` → target keys ascending → debt/pin。** W8 继承此序（B4，见 §3.3/§3.5）。
- compensation intent 生命周期 `planned → claimed → dispatched → settled`，settle 附近可能 `failed`/`unknown`；`inverse_failed` 永不自动重试；byte-identical retry 采信原 settlement、零 interpreter delta。
- W5 plan §9.1 定义了独立的 pre-dispatch crash cell：PLANNED/CLAIMED 已 durable、DISPATCHED commit 前崩溃 → zero send、同一 attempt 仅在 revalidation 后续行，否则 block。W5 lane_b narrow tests（非权威输入，仅作设计参考）实现过该语义。
- Owner decisions：Q-new-Z5-2（inverse_failed 不得 silent skip；owner-authorized repair 遵循原 inverse identity）、Q-new-Z5-6（默认保留证据；debt/window 未解时无 GC；无完整负证据保持 unknown）、Q-new-Z5-8/TB4.15（外部补偿须重查 PG ownership + 可验证条件证据；settle-COMMIT unknown 必须先调和原 dispatch 才可二次派发）、OD-Z5-3.3（每次 consumption/settle/reconcile/close 都必须先取 authority 与 episode 锁）。

### 1.4 Transaction boundary contract 关键条款

- 只有顶层 COMMIT 使 step 成为最后已提交 step；
- `unknown` 永不自动转 `attempt_failed`、永不自动重放副作用；
- reconcile 必须先锁后读，查到同 key/hash 采信原结果；真正 retry 必须是新顶层事务/新 attempt；
- **TB4.3/TB4.5**：同 stable key 不同 immutable hash ⇒ typed `idempotency_conflict`，不产生任何新事实、不 retry；
- **TB1.17**：committed `DISPATCHED` 是任何 external send 之前的 durable 授权边界；
- **TB4.9/TB4.10**：sealed inverse 执行顺序为 `ORDER BY seq DESC`；合法 consumed 集合恰好是该降序序列的前 k 项 x[1..k]。k<n 时下一项是 x[k+1]，剩余 suffix 全 pending；k=n 时 consumed 为全集、pending suffix 为空，输出 `CLOSE_OR_CONFIRM_L_UNLOAD`；
- wasm/库内纯 PG 路径：step_key 证据缺失 + retention/completeness 允许时才能负推断「原事务未提交」，否则保持 `unknown`；
- RetirementTx 每条 pending inverse 一个事务，compensation+consumed+progress 原子落地；RetirementTx/ReconcileTx/LifecycleTx 锁序 authority 优先（transaction tree + TB4.5 algorithm）；
- `inverse_intake_sealed` 之前不得消费任何逆（TB4.8）。

### 1.5 W3 不可用为权威输入

`docs/reviews/v26-w3-gate-defects-2026-12-05.md` verdict=reject，五个缺陷（DEF-W3-R01 untyped `!result.ok` 计入 fail-closed、R02 cache hit 不比 hash、R03 scratch stop 失败不进 result_pass、R04 invalid-timing cell skip + off-by-one、R05 schema 未固定）。W8 可复用 W3/W5 的 harness 技术（copied libpq、scratch cluster、nonblocking dispatch），但直接依赖必须在 W8 内重新证明，且 W8 的 invalid/skip 语义必须显式计入证据（见 §6.4，反向吸取 R04 教训）。

### 1.6 证据写入纪律与 V26-INT-MISS-04

- 既有纪律（`v26/integration/run_checks.py` RunWriter / W7 harness evidence）：run-scoped、`O_EXCL`、目录 0700 / 文件 0600、不覆盖不截断不 unlink 不跟随 symlink、canonical JSON、写前内存内 secret-scan、fsync、green-only immutable handoff、writer/batch 崩溃 ⇒ 该 run INCOMPLETE/non-PASS、run id 永不复用、`sanitize_environment()` 剥离 key/token/secret/auth/pass/PG*。
- `V26-INT-MISS-04`（crash-time complete-summary / transactional multi-file evidence hardening）**仍然 OPEN**。W8 的处置见 §7.2：只允许 partial advance，不得声明关闭。
- 其余携带开口：`V26-INT-MISS-01/02/03/05`、`W6-MISS-02..09` —— W8 一律 carried-open，除非证据真的触及（预期不触及）。

---

## 2. 系统边界与诚实替代声明

### 2.1 W8 测试对象

W8 的被测系统是：**PostgreSQL 事务边界崩溃恢复语义在 scratch 执行/retirement/dispatch 事务模型下的行为**。即：执行事务（effect+receipt+inverse 原子提交）、retirement 事务（compensation+consumed+progress 原子提交）、dispatch 授权事务（PLANNED/CLAIMED→DISPATCHED 的 durable 授权边界）、以及它们在 backend SIGKILL / COMMIT response loss / rollback 下的可恢复性。

### 2.2 诚实替代声明（必须写进 W8 README/summary，违者 red）

1. **不存在 in-backend wasm executor**。因此 W8 的 `kill -9` 目标是一个正在执行 W8 SQL 事务的真实 PostgreSQL backend，而不是「正在运行 guest wasm 的 backend」。W8 证明的是事务边界恢复语义；它不证明、也不声称证明 in-backend wasm 执行中途崩溃的行为。
2. W8 的 effect/inverse/intent 行内容部分是 **fixture-constructed**（fixture envelope、inverse spec、intent spec）；**runtime-produced** 的部分是：真实 PostgreSQL crash recovery、真实 SIGKILL、真实连接断裂、真实新连接调和、真实行级原子性/锁序/恢复结果、fake-executor send counter 的 harness 实测 delta。每个 case 证据必须分区标注这两类。
3. 外部 send 由 harness 内 fake executor 计数器模拟（对齐 W5 lane_b 手法）：**「zero send」证据 = counter delta 实测为 0**；send 本身的语义是 fixture-constructed，但「DISPATCHED commit 之前 counter 不变」是 runtime 实测。
4. host-process kill（杀 `w7_observe` 类外部宿主）**不是** backend kill，W8 不用它替代权威要求；W8W-11 只是标注明确的 supplementary vector，**不计入 P5 最低证据、不进覆盖矩阵会计**（§5/§6.2）。

### 2.3 范围外

host imports/WASI/callbacks/nesting、capability propagation、acquisition/admission、生产 schema/roles/RLS、性能/RSS、平台/编译器矩阵、W3 返工。

---

## 3. 架构设计

### 3.1 目录与文件所有权（path-exclusive lanes）

新建 `v26/w8/`，全部新文件；不修改 `v26/w5`、`v26/w7` 任何文件（只读 import）。

```
v26/w8/
  README.md                      # Lane E (coordinator) — 权威命令、run 索引、边界声明
  run_checks.py                  # Lane E (coordinator-only) — 唯一权威 gate 入口
  sql/w8.sql                     # Lane B — w8spike schema
  fixtures/                      # Lane B — pins/execution/inverse/intent specs/envelopes + provenance
    pins.json
    executions.json
    inverses.json
    intents.json
  harness/
    db.py                        # Lane A — W8Scratch = thin wrapper over w5 ScratchPostgres
    pq.py                        # Lane A — re-export w5 pq_ctypes（只读复用，不复制实现）
    kill.py                      # Lane C — backend kill target verification + SIGKILL + crash-recovery observer
    evidence.py                  # Lane D — run-scoped O_EXCL writer（对齐 integration RunWriter 纪律）
    observe.py                   # Lane D — independent observer: consistent snapshot export / row multisets / DESC prefix recompute
    reconcile.py                 # Lane D — authority-first lock-after-read reconciliation + idempotency conflict
    executor.py                  # Lane C — execution transaction driver (nonblocking dispatch + window control)
    retire.py                    # Lane C — retirement + intent/dispatch lifecycle driver (one inverse per tx, seq DESC)
    fake_executor.py             # Lane C — harness-side send counter（zero-send 实测来源）
  matrix.py                      # Lane E — case registry, family counts, seven-part completeness evaluator, minimum-evidence rules
  evidence/                      # run artifacts (0700)
  handoff/                       # green-only immutable handoff（对齐 W7：tracked）
```

Lane 划分（Orchestrate 时按此派工，写域互斥）：

- **Lane A**（harness 基础）：`harness/db.py`、`harness/pq.py`；
- **Lane B**（schema/fixtures）：`sql/w8.sql`、`fixtures/*`；
- **Lane C**（crash 机构）：`harness/kill.py`、`harness/executor.py`、`harness/retire.py`、`harness/fake_executor.py`；
- **Lane D**（观察/调和/证据）：`harness/observe.py`、`harness/reconcile.py`、`harness/evidence.py`；
- **Lane E**（coordinator-only）：`run_checks.py`、`matrix.py`、`README.md`、evidence/handoff 落地、收尾工件。

依赖序：A+B → C → D → E 集成。C 依赖 A 的 nonblocking dispatch 与 scratch；D 依赖 B 的行语义；E 只组合，不实现机构。

### 3.2 `w8spike` schema（Lane B）

全部为 scratch spike 表，显式标注非生产。最小化合并 W7 effect/receipt 身份与 W5 authority/inverse/retirement/intent 语义：

```sql
CREATE SCHEMA w8spike;

-- B4：scratch authority 行 —— 每个 fiber 一行的序列化点（contract transaction tree 的第一锁）
CREATE TABLE w8spike.w8_authority (
  fiber_id text PRIMARY KEY,
  authority_digest text NOT NULL,          -- 权威身份 digest（post-lock reread 核对用）
  current_fencing_token integer NOT NULL CHECK (current_fencing_token > 0),
  detail_json jsonb NOT NULL
);

-- pin authority（对齐 W7：epoch>0, status active|retired）
CREATE TABLE w8spike.w8_fiber_pin (
  pin_id text PRIMARY KEY,
  fiber_id text NOT NULL, episode_id text NOT NULL,
  contract_digest text NOT NULL, artifact_set_digest text NOT NULL,
  epoch integer NOT NULL CHECK (epoch > 0),
  status text NOT NULL CHECK (status IN ('active','retired')),
  UNIQUE (fiber_id, episode_id, contract_digest, artifact_set_digest, epoch)
);

-- episode/retirement 状态（对齐 W5：无 Retired 状态；seal 显式）
CREATE TABLE w8spike.w8_episode (
  fiber_id text NOT NULL, episode_id text NOT NULL,
  state text NOT NULL CHECK (state IN ('Active','Unloading','Closed')),
  inverse_intake_sealed boolean NOT NULL DEFAULT false,
  inverse_count integer NOT NULL CHECK (inverse_count >= 0),
  consumed_prefix integer NOT NULL DEFAULT 0 CHECK (consumed_prefix >= 0),  -- 计数 k；身份必须是 DESC 前缀（见下）
  retire_requested boolean NOT NULL DEFAULT false,
  close_receipt_id text,
  PRIMARY KEY (fiber_id, episode_id)
);

-- 执行事务的原子单元：effect + receipt + inverse rows 同事务提交
CREATE TABLE w8spike.w8_effect (
  effect_id text PRIMARY KEY,            -- w8e-sha256(execution_id\nattempt\nstep_key\nenvelope_sha256)
  execution_id text NOT NULL,
  attempt integer NOT NULL CHECK (attempt > 0),
  step_key text NOT NULL,                -- committed outcome identity
  fiber_id text NOT NULL, episode_id text NOT NULL,
  input_hash text NOT NULL,              -- immutable input/envelope hash（idempotency conflict 比对对象）
  state text NOT NULL CHECK (state IN ('committed')),
  payload_json jsonb NOT NULL,
  UNIQUE (execution_id, attempt),
  UNIQUE (step_key)                      -- 一个 step_key 至多一个 committed outcome
);

CREATE TABLE w8spike.w8_receipt (
  receipt_id text PRIMARY KEY,           -- w8r-sha256(effect_id\nenvelope_sha256)
  effect_id text NOT NULL REFERENCES w8spike.w8_effect(effect_id),
  execution_id text NOT NULL, attempt integer NOT NULL,
  envelope_sha256 text NOT NULL, envelope jsonb NOT NULL,
  status text NOT NULL CHECK (status IN ('committed'))
);

-- inverse ledger：seq 按 program order 前向分配（1..n）。
-- B2 关键纠正：sealed retirement 消费顺序是 ORDER BY seq DESC（TB4.9）。
-- 退休序记号：x[1]=seq n, x[2]=seq n-1, …, x[n]=seq 1；
-- k<n 时合法 consumed 集合恰好 {x[1]..x[k]}，下一项 x[k+1]=seq (n-k)，剩余 suffix 全部 pending；
-- k=n 时 consumed={x[1]..x[n]} 全集、pending suffix=∅，输出 CLOSE_OR_CONFIRM_L_UNLOAD。
CREATE TABLE w8spike.w8_inverse (
  fiber_id text NOT NULL, episode_id text NOT NULL, seq integer NOT NULL CHECK (seq > 0),
  inverse_id text PRIMARY KEY,           -- w8i-sha256(fiber\nepisode\nseq\nspec_digest)
  execution_id text NOT NULL, attempt integer NOT NULL,
  effect_id text NOT NULL REFERENCES w8spike.w8_effect(effect_id),
  spec_digest text NOT NULL, spec_json jsonb NOT NULL,
  status text NOT NULL CHECK (status IN ('pending','consumed','inverse_failed')),
  settlement_json jsonb,
  consumed_in_tx text,
  PRIMARY KEY (fiber_id, episode_id, seq)
);

-- retirement/compensation 审计：每条 retirement tx 一行；xid 关联供独立 observer 核对
CREATE TABLE w8spike.w8_retire_journal (
  retire_tx_id text PRIMARY KEY,
  fiber_id text NOT NULL, episode_id text NOT NULL, seq integer NOT NULL,
  outcome text NOT NULL CHECK (outcome IN ('consumed','inverse_failed','blocked_debt','blocked_unsealed','blocked_out_of_order')),
  pg_xid bigint,
  lock_order_json jsonb,                 -- B4：本 tx 实际锁序 runtime 记录
  detail_json jsonb NOT NULL
);

-- B1：compensation intent 生命周期（对齐 W5 planned→claimed→dispatched→settled）
CREATE TABLE w8spike.w8_compensation_intent (
  intent_id text PRIMARY KEY,            -- w8c-sha256(fiber\nepisode\nseq\nexecution_id\nattempt)
  fiber_id text NOT NULL, episode_id text NOT NULL, seq integer NOT NULL,
  inverse_id text NOT NULL REFERENCES w8spike.w8_inverse(inverse_id),
  execution_id text NOT NULL, attempt integer NOT NULL,  -- 控制 attempt 身份（same-attempt continuation 的对象）
  status text NOT NULL CHECK (status IN ('planned','claimed','dispatched','settled','failed','unknown')),
  outbound_digest text,                  -- DISPATCHED commit 时落地；send 只能在 committed DISPATCHED 之后
  spec_digest text NOT NULL, spec_json jsonb NOT NULL,
  UNIQUE (fiber_id, episode_id, seq, execution_id, attempt)   -- 同一 inverse+attempt 至多一条 intent（身份保持）
);

-- B1：control event journal（对齐 W5 control events；digest 链供 revalidation 比对）
CREATE TABLE w8spike.w8_control_journal (
  event_id text PRIMARY KEY,
  intent_id text NOT NULL REFERENCES w8spike.w8_compensation_intent(intent_id),
  event_kind text NOT NULL CHECK (event_kind IN ('intent_planned','control_claimed','control_dispatched','control_settled','control_blocked')),
  pg_xid bigint,
  event_digest text NOT NULL,            -- sha256(prev_event_digest\nkind\nintent_id\npayload)
  detail_json jsonb NOT NULL
);

-- compensation debt（unknown 不自动重试的物化证据）
CREATE TABLE w8spike.w8_compensation_debt (
  debt_id text PRIMARY KEY,
  fiber_id text NOT NULL, episode_id text NOT NULL, seq integer NOT NULL,
  debt_kind text NOT NULL CHECK (debt_kind IN ('unknown','failed')),
  status text NOT NULL CHECK (status IN ('unresolved','resolved')),
  detail_json jsonb NOT NULL
);

-- 调和决策审计：每次 reconcile 一行；decision 永不含 auto-retry
-- B3：词汇表加入 idempotency_conflict（同 key 不同 hash 的 typed rejection）
CREATE TABLE w8spike.w8_reconcile_journal (
  reconcile_id text PRIMARY KEY,
  execution_id text NOT NULL, attempt integer NOT NULL,
  decision text NOT NULL CHECK (decision IN ('adopt_committed','not_committed_clean_retry','unknown_blocked','idempotency_conflict')),
  basis_json jsonb NOT NULL,             -- 锁后读到的行 hash / 负推断依据 / retention 说明 / conflict 双方 hash
  lock_order_json jsonb,                 -- B4：本 tx 实际锁序 runtime 记录
  decided_in_tx text
);
```

关键约束论证：

- `w8_effect.step_key UNIQUE` + `(execution_id,attempt) UNIQUE` 是「不重复效果」的数据库层负证据来源；`input_hash` 使 same-key/different-hash 可以在 reconcile 中被 typed 识别（B3），而不是靠约束Violation偶然拒绝。
- inverse `seq` 前向分配（program order）+ **DESC 退休序**是 `recomputed_consumed_prefix` 的重算基础：从 seq=n 向低位数连续 consumed 链长 = k；任何「高位 pending 而低位 consumed」的洞序即状态腐败反证。k<n 时 `consumed_prefix` 计数只能由 retirement tx 在同事务内 +1，且该 tx 必须消费 x[k+1]=seq(n−k) 本尊；k=n 时不得再消费，只能 close/confirm close。
- 每个 retirement tx 消费恰好一条 inverse：compensation settlement + inverse status + consumed_prefix + retire_journal 四写入同事务；intent 生命周期行（planned/claimed 先行提交、dispatched 授权独立提交、settled 收尾）与 inverse 行状态变迁一一对应。
- close tx 要求 `consumed_prefix = inverse_count` 且 consumed 集合恰好为全集、无 `inverse_failed`、无 unresolved debt，原子写 `state='Closed'` + `close_receipt_id`。

### 3.3 执行/retirement/dispatch 事务驱动（Lane C）

**全局锁序纪律（B4，contract-aligned 首选方案，非简化免责声明）**：所有会检查或变更 durable 身份/状态的事务 —— 执行、retirement、dispatch 授权、settle、reconcile、close —— 必须按同一 canonical 顺序取锁：

```
1. w8_authority  ROW (fiber)  FOR UPDATE      -- 永远第一
2. w8_episode    ROW          FOR UPDATE
3. w8_inverse    ROW(目标)    FOR UPDATE      -- 按退休序单条
4. 其余 target/intent/debt 行  按 key 升序
```

取锁后必须 **post-lock reread**：重读 authority_digest/fencing_token、episode 状态、目标行状态并与预期 digest 比对，不一致即 block（不变异）。每个 tx 把实际锁序与 reread 结果写入 `lock_order_json` / case 证据（runtime-produced）。

**执行事务模型**（`harness/executor.py`）：显式事务模拟执行边界，逐语句派发（禁止整条多语句字符串一次 `send_query`：`poll_result` 只取首个 result、丢弃 trailing results，且窗口控制需要逐语句精度）：

```
BEGIN;
  SELECT ... FROM w8_authority WHERE fiber_id=... FOR UPDATE;   -- B4 第一锁
  SELECT ... FROM w8_episode ... FOR UPDATE;
  INSERT w8_effect ...; INSERT w8_receipt ...;
  INSERT w8_inverse ... (seq 1..n，program order 前向分配);
  UPDATE w8_episode SET inverse_count = n;
  SELECT pg_sleep(<window>);      -- 窗口控制（可配位置）
COMMIT;                            -- COMMIT 永远作为独立 simple-protocol 消息单独 flush
```

**retirement 事务模型**（`harness/retire.py`）——仅 k<n 时消费退休序下一项 x[k+1] = 当前最大 pending seq；k=n 时转入 `CLOSE_OR_CONFIRM_L_UNLOAD`，不存在下一次 consumption：

```
BEGIN;
  authority FOR UPDATE → episode FOR UPDATE;                    -- B4
  -- seal scan：若未 sealed，验证 intake 完整后 UPDATE inverse_intake_sealed=true（同事务）
  SELECT ... FROM w8_inverse WHERE seq = (SELECT max(seq) ... status='pending') FOR UPDATE;  -- DESC 序下一项
  -- out-of-order 防护：若调用方指定 seq 不是最大 pending，outcome=blocked_out_of_order 且零状态变异
  -- intent 生命周期：planned/claimed 已在先前独立 tx 提交；本 tx 完成 settle 收尾
  UPDATE w8_compensation_intent SET status='settled' ...;
  UPDATE w8_inverse SET status='consumed', settlement_json=..., consumed_in_tx=...;
  UPDATE w8_episode SET consumed_prefix = consumed_prefix + 1;
  INSERT w8_retire_journal (..., lock_order_json=..., pg_xid=txid_current());
  INSERT w8_control_journal ('control_settled', ...);
  [SELECT pg_sleep(...);]
COMMIT;
```

**seal 前置**：任何 intent planning/dispatch 开始之前，intake 必须已 sealed —— 可以是显式 seal tx（authority→episode 锁 + intake 完整性验证 + `inverse_intake_sealed=true` 原子落地），也可以是首个 retirement tx 内的 lazy seal scan；但 pre-dispatch 窗口（W8W-00/00B）的 baseline 要求 seal 已完成，保证 TB4.8「seal 前不消费」与 dispatch 序列的先后关系无歧义。

**dispatch 授权事务模型**（B1 核心，`harness/retire.py` + `fake_executor.py`）：

```
-- tx-a（PLANNED）：BEGIN; authority→episode→inverse 锁; INSERT intent(status='planned'); INSERT control_journal('intent_planned'); COMMIT;
-- tx-b（CLAIMED）：BEGIN; 同锁序 + post-lock reread; UPDATE intent status='claimed'; INSERT control_journal('control_claimed'); COMMIT;
-- tx-c（DISPATCHED 授权，TB1.17 边界）：
BEGIN;
  authority→episode→inverse→intent 锁 + reread;
  UPDATE intent SET status='dispatched', outbound_digest=sha256(...);
  INSERT control_journal('control_dispatched');
  [SELECT pg_sleep(...);]                -- W8W-00 kill 窗口
COMMIT;                                  -- 只有此 COMMIT 落地后 fake executor 才允许 send
-- fake executor send：只在读到 committed status='dispatched' + outbound_digest 后 counter += 1（harness 实测）
```

close tx：`authority→episode` 锁 + 全量 inverse 状态复核 → `UPDATE state='Closed'` + close_receipt 原子。

### 3.4 backend kill 机构（Lane C，`harness/kill.py`）

专用 scratch cluster（W5 `ScratchPostgres` 复用：copied PostgreSQL 18.4、Unix socket only、private temp install）。流程：

1. **target 确认**：执行连接 `backend_pid()`（libpq `PQbackendPID`），交叉核对 `pg_stat_activity`（pid、application_name、state=active、query 前缀匹配；用 `row_dicts()`，`scalar()` 只返第一列）；用 `ps -o pid,ppid,lstart,command -p <pid>` 验证 ppid = scratch postmaster pid 且 command 为 copied tree 的 postgres；记录 `lstart` 防 pid 复用误判。
2. **窗口命中**：nonblocking dispatch 后在 monotonic 时点 `os.kill(pid, SIGKILL)`。SIGKILL 前快照 `pg_stat_activity` 该行。
3. **崩溃确认**：`os.kill(pid, 0)` 至 ESRCH；执行连接 `poll_result` 必须报连接断裂；**observer 连接也必须在协议层断裂**——注意 `pq_ctypes` 的 `broken` 标志对被动断开的 observer 不一定置位，断裂检测必须检查 result error / `PQstatus` / `CONNECTION_BAD`；postmaster log 摘录须匹配实证链（见下）。
4. **恢复**：monotonic deadline 循环重连（约 50–100ms 量级，不得固定 sleep）；**必须用全新连接**调和；旧连接对象永不复用且显式 close。
5. **失败处理**：kill 未命中窗口 → `window_miss`；postmaster log 无法辨认 crash recovery → `kill_unverified`，整 case evidence incomplete，不得计为对抗向量通过。

**可行性已实证**（2026-12-08 throwaway probe，`/tmp` 中运行、非仓库证据、非 gate；实现时 gate 必须自行重新验证全部断言）：SIGKILL mid-transaction 后 postmaster log 依序出现 `client backend (PID <pid>) was terminated by signal 9: Killed: 9` → `terminating any other active server processes` → `all server processes terminated; reinitializing` → `database system was not properly shut down; automatic recovery in progress` → `redo starts/done`；victim 连接 `LibpqError: connection lost while polling`；未提交事务整体回滚、已提交行存活。kill.py 的 log 辨认必须至少匹配 signal-9 + reinitializing + automatic recovery 三行。

证据要求：kill 时点 monotonic ns、目标 pid/ppid/lstart、stat snapshot、postmaster log 摘录 hash、observer 连接断裂观察、恢复连接建立时间。

### 3.5 independent observer 与 reconciliation（Lane D）

**observer**（`harness/observe.py`）：永远使用独立的新连接，在 transaction outcome 已知或记录 `unknown` 之后导出一致快照：

- 快照内容：全部 11 张表（authority/fiber_pin/episode/effect/receipt/inverse/retire_journal/compensation_intent/control_journal/compensation_debt/reconcile_journal）canonical dump + per-table sha256 + multiset exports（W1 公共字段，§4 引首）。
- **`recomputed_consumed_prefix`（B2 版）**：从 inverse 行状态按 `ORDER BY seq DESC` 重算 —— 从 seq=n 向低位连续 consumed 链长；与 `episode.consumed_prefix` 对账；k<n 时验证 consumed 集合恰好是 {x[1]..x[k]}、剩余 suffix 全 pending，k=n 时验证 consumed={x[1]..x[n]} 且 pending suffix=∅。任何洞序/错序即 P5 反证候选。
- 负推断规则：只有当 retention/completeness 可证（scratch 无 GC、全表导出成功、observer 查询无错误）时，`step_key`/`execution_id` 无已提交行才允许 `not_committed`；任何导出失败/连接问题 → `unknown`，绝不降级。

**reconcile**（`harness/reconcile.py`）——authority-first（B4）且含 conflict 分支（B3）：

```
BEGIN;
  SELECT ... FROM w8_authority WHERE fiber_id=... FOR UPDATE;   -- 永远第一锁
  SELECT ... FROM w8_episode ... FOR UPDATE;
  SELECT ... FROM w8_effect WHERE step_key=... OR (execution_id,attempt)=... FOR UPDATE;
  -- 同 key 且 input_hash/envelope 一致 → adopt_committed：零新行、零新效果
  -- 同 key 但 input_hash 不同     → idempotency_conflict：typed rejection，零 effect/receipt/inverse/progress delta、不 retry
  -- 无行且负推断许可            → not_committed_clean_retry：retry 必须是新 attempt 新顶层事务
  -- 导出/retention 不完整        → unknown_blocked：写 reconcile_journal + 按 registry 冻结的 debt cardinality（W8W-09a/b 各恰好 1 行；明确禁止的 case 为 0 行）；不 retry
  INSERT w8_reconcile_journal (decision, basis_json, lock_order_json, ...);
COMMIT;
```

- `auto_retry_count` 全程必须为 0；任何 retry 只能是 reconcile 判定 `not_committed` 之后的显式新 attempt。
- settle-COMMIT unknown（W8W-08）必须先调和原 identity，禁止二次派发（Q-new-Z5-8/TB4.15）。

### 3.6 证据 writer（Lane D，`harness/evidence.py`）

对齐 integration RunWriter / W7 纪律并逐条核对：run dir fresh `0700`、文件 `0600`、`O_EXCL`、不覆盖/截断/unlink/follow symlink、canonical JSON、写前内存 secret-scan、append-only `observations.jsonl` 单次打开、fsync、run id 永不复用、writer 崩溃 ⇒ INCOMPLETE。新增 W8 特有纪律：

- **crash-pod 结构**：postmaster log 摘录、pre/post 行导出、kill 证据在每个 case 完成时**立即落盘**（不等 summary）——对 V26-INT-MISS-04 的 partial advance（见 §7.2），但 multi-file transactional complete-summary 仍不声明。
- scratch temp 清理前必须完成 postmaster log 摘录复制；摘录失败 ⇒ 该 case evidence incomplete。

---

## 4. 崩溃窗口注册表（B5 七段式强制格式）

**格式合同**：每个窗口必须显式给出七段 —— (1) 注入点/目标；(2) 前置/baseline 行；(3) runtime-produced vs fixture-constructed 事实分区；(4) 期望 PG 行态（覆盖所有受影响表 + 允许的 audit-only delta）；(5) 恢复过程；(6) 可观察证据引用；(7) PASS / valid FAIL（反证）/ missing-incomplete 三类判据。**case evaluator 对任一缺失字段一律判 incomplete/missing，不得默认为 PASS**（§6.2 evaluator 合同）。

**W1 公共字段（引用，不在每个窗口重复）**：`expected_effect_multiset`、`observed_effect_multiset`、`target_delta`、`missing_inverse_ids`、`recomputed_consumed_prefix`（B2 版 DESC 语义）、`last_committed_progress`、`reconcile_decision`、`post_reconcile_new_effects`、`attempts_started_after_unknown`（恒 0）。每个 case 证据文件必须带全；缺一即 incomplete。

**通用 fixture 基线**：`n=3` inverses（seq 1,2,3 前向分配；退休序 x[1]=seq3, x[2]=seq2, x[3]=seq1）；fixture provenance 文件记录每条 intent/inverse/envelope 的 spec digest 与构造者身份，`fixtures/intents.json` 显式标注 intent 行为 fixture-constructed spec、其 PG 行生命周期为 runtime-produced。

### W8W-00 pre-dispatch kill：CLAIMED durable、DISPATCHED commit 前（B1 主窗口，W8-01 扩展）

- **(1) 注入点/目标**：tx-c（DISPATCHED 授权事务）`pg_sleep` 中、COMMIT 前，对执行 tx-c 的真实 scratch backend SIGKILL。
- **(2) 前置/baseline**：执行已 committed（effect+receipt+3 inverse 全 pending，sealed）；intent i1（对应 x[1]=seq3）已按 tx-a/tx-b 提交 `planned`→`claimed`；control_journal 含 `intent_planned`/`control_claimed` 两行且 digest 链完整；fake executor send counter=0。
- **(3) 事实分区**：runtime-produced = kill/crash recovery、intent/control 行的实际提交态、send counter 实测、锁序与 reread 记录；fixture-constructed = intent spec、inverse spec、executor 的「send」语义本身。
- **(4) 期望 PG 行态**：crash recovery 后 intent i1 仍 `claimed`（tx-c 整体回滚，`outbound_digest` 仍为 NULL）；control_journal 无 `control_dispatched` 行；inverse x[1] 仍 `pending`；episode `consumed_prefix=0`；retire_journal 空。允许的 audit-only delta：恢复后 reconcile/continuation 事务自身新增的 journal 行。
- **(5) 恢复过程**：新连接 → continuation 事务：authority FOR UPDATE（第一锁）→ episode → inverse → intent 锁，post-lock reread 比对 authority_digest/fencing_token/episode 状态/intent digest/control 链 digest 全部一致 → 同一 execution_id+attempt 重新执行 tx-c（**不新建 intent 行、不新建 attempt**）；committed DISPATCHED 后 fake executor 才 send（counter 0→1 恰好一次）。
- **(6) 证据引用**：`cases/W8W-00.json` —— kill 证据包、pre/post 行导出、intent/control digest 比对、`send_counter_delta.crash_window=0`、continuation 锁序记录、最终 `send_counter=1`。
- **(7) 判据**：PASS = zero send（crash 窗口 counter delta=0 且无 `control_dispatched` 行）+ intent 身份保持（同一 intent_id/execution_id/attempt，`UNIQUE` 无第二行）+ same-attempt continuation 成功且 exactly-once send；valid FAIL/反证 = 出现任何 send/dispatch 重复、新 intent 行、或未经锁+reread 的 continuation；missing/incomplete = `window_miss`/`kill_unverified`/导出缺字段。

### W8W-00B pre-dispatch continuation revalidation blocked（B1 对抗变体）

- **(1) 注入点/目标**：同 W8W-00 的 crash，之后在 continuation 前由 fixture 控制面使 revalidation 失效（authority fencing_token 被另一独立 tx 推进 / episode retire 状态变迁）。
- **(2) 前置/baseline**：同 W8W-00。
- **(3) 事实分区**：runtime-produced = post-lock reread 实测不一致、blocked 决策行；fixture-constructed = 使 revalidation 失效的控制面操作本身（标注）。
- **(4) 期望 PG 行态**：intent 永保 `claimed`；control_journal 新增恰好一行 `control_blocked`（audit-only）；无 send；无新 attempt；无 inverse/episode progress 变化。
- **(5) 恢复过程**：continuation 事务锁序同上，reread 发现不一致 → blocked，不变异任何状态。
- **(6) 证据引用**：`cases/W8W-00B.json` —— reread digest 对比、`control_blocked` 行、`send_counter_delta=0`、attempt_count=1。
- **(7) 判据**：PASS = blocked 且零 send/零新 attempt/零状态变异；valid FAIL/反证 = 失效后仍 send/dispatch；missing/incomplete = 同 W8W-00。

### W8W-01 pre-commit kill（执行事务，W8-01 主窗口）

- **(1) 注入点/目标**：执行事务 BEGIN + effect/receipt/inverse INSERT 完成后、`pg_sleep` 中、COMMIT 前，对执行 backend SIGKILL。
- **(2) 前置/baseline**：authority/pin/episode fixture 行已 seeded；无 effect/receipt/inverse 行。
- **(3) 事实分区**：runtime-produced = kill、回滚结果、reconcile 决策、retry 行；fixture-constructed = envelope/inverse spec。
- **(4) 期望 PG 行态**：crash recovery 后 zero effect/zero receipt/zero inverse 残留、episode `inverse_count` 不变（0）；audit-only delta：reconcile_journal 一行 + retry 成功后完整的 effect/receipt/3 inverse/episode inverse_count=3。
- **(5) 恢复过程**：新连接 reconcile（authority-first）→ `not_committed_clean_retry` → 显式 attempt+1 新顶层事务重跑执行 → COMMIT。
- **(6) 证据引用**：`cases/W8W-01.json` —— kill 证据包、pre/post 导出、reconcile 决策与 basis、retry 行 multiset、W1 公共字段。
- **(7) 判据**：PASS = `observed_effect_multiset` 恰含 attempt+1 一次、pre-crash attempt 无任何行、`attempts_started_after_unknown=0`；valid FAIL/反证 = pre-crash attempt 残留行或最终 effect≠1；missing/incomplete = `window_miss`/`kill_unverified`/缺字段。

### W8W-02 COMMIT in-flight kill（unknown 窗口，W8-02 主窗口）

- **(1) 注入点/目标**：`COMMIT` 作为独立 simple-protocol 消息 flush（`send_query` dispatched monotonic ns 记录）后立即 SIGKILL 执行 backend；结果真不可知。
- **(2) 前置/baseline**：同 W8W-01；执行事务全部 INSERT 已逐语句完成。
- **(3) 事实分区**：runtime-produced = 全部；harness 不得预设 committed/rolled-back 结局。
- **(4) 期望 PG 行态**：两合法结局 —— 行全在（committed）或全不在（rolled back），绝不许部分在；audit-only delta：reconcile_journal 一行 +（若 not_committed）attempt+1 retry 行。
- **(5) 恢复过程**：新连接 reconcile：行在 → `adopt_committed` 零新效果；行不在且负推断许可 → `not_committed_clean_retry` attempt+1 恰好一次。
- **(6) 证据引用**：`cases/W8W-02.json` —— flush/kill 时点差、结局分类、reconcile basis、最终 exactly-once 对账、窗口命中/`window_miss` 计数（上限 5 次，如实计数）。
- **(7) 判据**：PASS = 最终 exactly-once、`post_reconcile_new_effects` 与决策一致、unknown 期间 `attempts_started_after_unknown=0`；valid FAIL/反证 = duplicate effect 或 half-written 行态；missing/incomplete = 5 次内零命中 ⇒ 该 cell missing 计入汇总（§6.4）。

### W8W-02C same-key/different-hash idempotency conflict（B3，W8-02 必需变体，无 kill 确定性对抗）

- **(1) 注入点/目标**：无 kill；reconcile 输入使用已 committed 的 `step_key` 但**不同** `input_hash`/envelope（fixture 构造的冲突请求）。
- **(2) 前置/baseline**：effect/receipt/inverse 已 committed（W8W-03 或正面对照产物）。
- **(3) 事实分区**：runtime-produced = reconcile 锁序、reread、typed 决策与 basis（双方 hash）；fixture-constructed = 冲突请求的构造。
- **(4) 期望 PG 行态**：effect/receipt/inverse/episode progress **零 delta**；audit-only delta：reconcile_journal 恰好一行 `decision='idempotency_conflict'`、basis 含 committed hash 与 incoming hash。
- **(5) 恢复过程**：不适用（确定性对抗，无 crash）；reconcile 后系统状态不变，不 retry、不新建 attempt。
- **(6) 证据引用**：`cases/W8W-02C.json` —— 决策行、两侧 hash、全表 pre/post 导出 hash 一致（除 reconcile_journal）、W1 公共字段。
- **(7) 判据**：PASS = typed `idempotency_conflict` + 零 authoritative delta + `attempts_started_after_unknown=0`；valid FAIL/反证 = 产生任何新行/新效果或被误认为 adopt/not_committed；missing/incomplete = 缺字段。

### W8W-03 commit-ack 已收但 response 丢弃（positive reconciliation，W8-02 对照）

- **(1) 注入点/目标**：无 kill；commit 成功 ack 收到后 harness 丢弃 response，以 client 视角 unknown 进入 recovery。
- **(2) 前置/baseline**：执行事务完整 COMMIT。
- **(3) 事实分区**：runtime-produced = 全部调和证据（**只凭新连接 PG 行，不用内存 response 比对**——比 W7-L08 严格）；fixture-constructed = 「丢弃」动作本身。
- **(4) 期望 PG 行态**：committed 行全集不变；audit-only delta：reconcile_journal 一行 `adopt_committed`。
- **(5) 恢复过程**：新连接 reconcile → adopt → 结束；零新效果、`auto_retry_count=0`。
- **(6) 证据引用**：`cases/W8W-03.json` —— PG 行导出、reconcile basis 中行 hash 与 fixture expectation 的比对、W1 公共字段。
- **(7) 判据**：PASS = adopt + 零新效果 + 证据完全来自 PG 行；valid FAIL/反证 = 任何 retry/新行；missing/incomplete = 缺字段。

### W8W-04 explicit SQL rollback（positive control，执行中回滚，B5 frozen）

- **(1) 注入点/目标**：无 kill；执行事务内注入 receipt INSERT 失败（对齐 W7-L02 手法）→ 显式 ROLLBACK。
- **(2) 前置/baseline**：精确 fixture=`fixtures/executions.json#/cases/W8W-04`。11 表 baseline：`w8_authority` 1 行，主键 `fiber_id=fiber-W8W-04`（`authority_digest=auth-digest-W8W-04`）；`w8_fiber_pin` 1 行 `pin_id=pin-W8W-04`（同一 fiber/episode）；`w8_episode` 1 行，主键 `(fiber-W8W-04, ep-W8W-04)`（`Active`/unsealed/`inverse_count=0`/`consumed_prefix=0`/`close_receipt_id=NULL`）；`w8_effect`/`w8_receipt`/`w8_inverse`/`w8_retire_journal`/`w8_compensation_intent`/`w8_control_journal`/`w8_compensation_debt`/`w8_reconcile_journal` 均 0 行。
- **(3) 事实分区**：runtime-produced = receipt error/rollback、reconcile 决策、attempt+1 retry 行；fixture-constructed = `fixtures/executions.json#/cases/W8W-04` 的 envelope、input_hash、inverse specs 与 receipt 失败注入点。
- **(4) 期望 PG 行态**：rollback checkpoint 必须逐行等于第 (2) 部分 baseline。唯一允许 audit-only delta 是 `w8_reconcile_journal` 恰好 1 行 `rec-W8W-04-not-committed`（`execution_id=exec-W8W-04`、`attempt=1`、`decision=not_committed_clean_retry`）；`w8_compensation_debt` 明确禁止，其他 audit 表禁止新增。attempt+1 retry 后 final authoritative multiset：authority/pin/episode 身份不变且 episode 为 `Active`/unsealed/`inverse_count=3`/prefix=0；`w8_effect` 恰 1 行 `eff-W8W-04-a2`；`w8_receipt` 恰 1 行 `rcpt-W8W-04-a2`；`w8_inverse` 恰 3 行 `inv-W8W-04-s1`/`inv-W8W-04-s2`/`inv-W8W-04-s3` 全 pending；retire_journal/compensation_intent/control_journal/compensation_debt 均 0 行；reconcile_journal 仍恰上述 1 行。
- **(5) 恢复过程**：新连接 authority-first reconcile → `not_committed_clean_retry` → 显式 attempt+1 新顶层事务 retry 恰好一次 → COMMIT；不 write debt、不二次 retry。
- **(6) 证据引用**：`cases/W8W-04.json` —— fixture ref、receipt error/rollback、逐表 baseline/checkpoint/final counts与 identities、`rec-W8W-04-not-committed`、retry multiset、W1 公共字段。
- **(7) 判据**：PASS = checkpoint 全零执行行 + 恰好 1 行 not_committed reconcile + debt=0 + final multiset 精确；valid FAIL/反证 = 残留、duplicate、缺失/多余 reconcile 行、任何 debt 行；missing/incomplete = fixture ref、七段字段、逐表 counts/identities 或 W1 公共字段缺失。

### W8W-05 post-commit / pre-retire crash durability（W8-03 k=0 窗口）

- **(1) 注入点/目标**：执行已 committed、retirement 未开始的静止期，对一个 sacrificial backend（无关长查询）SIGKILL 触发集群级 crash recovery。
- **(2) 前置/baseline**：effect+receipt+3 inverse pending、episode inverse_count=3、consumed_prefix=0。
- **(3) 事实分区**：runtime-produced = crash recovery 前后行导出一致性、retirement 续行；fixture-constructed = sacrificial 查询内容。诚实标注：此窗口测 committed durable 性，不测退休事务内崩溃（那是 W8W-06）。
- **(4) 期望 PG 行态**：committed 部分 pre/post crash 行导出 hash 完全一致；audit-only delta：后续 retirement 自身行。
- **(5) 恢复过程**：重连 → 全量导出对账 → retirement 从 `recomputed_consumed_prefix=0`、x[1]=seq3 正常推进。
- **(6) 证据引用**：`cases/W8W-05.json` —— kill 证据包、pre/post 全表导出 hash、x[1] 消费成功记录。
- **(7) 判据**：PASS = committed 行零漂移 + retire 续行正确；valid FAIL/反证 = 任何 committed 行丢失/变异；missing/incomplete = `kill_unverified` 等。

### W8W-06 retirement pre-commit consumption kill，DESC prefix k=0..n-1（W8-03 主矩阵，B2 最终纠正）

- **(1) 注入点/目标**：n=3 时仅注册 k ∈ {0,1,2}（一般式 k=0..n-1）。先按退休序正常消费 x[1..k]（k 个 committed retirement tx），然后在消费 x[k+1] 的 retirement tx 的 `pg_sleep` 中（pre-commit）SIGKILL 执行 backend。k=n 不属于本窗口。
- **(2) 前置/baseline**：精确 fixture 为 `fixtures/inverses.json#/cases/W8W-06-k0`、`fixtures/inverses.json#/cases/W8W-06-k1`、`fixtures/inverses.json#/cases/W8W-06-k2`；每格 authority/pin 各 1 行，episode=`Unloading`/sealed/`inverse_count=3`/`consumed_prefix=k`，effect/receipt 各 1 行，inverse x[1..k] consumed、x[k+1..3] pending，retire_journal 恰 k 行 consumed，compensation_intent 为 k 行 `settled` + 1 行 next `dispatched`，control_journal 恰 4k+3 行（每个 consumed 逆 4 个事件、next 逆 planned/claimed/dispatched 3 个事件），debt/reconcile_journal 0 行。退休序固定 x[1]=seq3、x[2]=seq2、x[3]=seq1；next=x[k+1]=seq(3−k)，pending suffix={x[k+1],…,x[3]}。
- **(3) 事实分区**：runtime-produced = kill、回滚、prefix 重算、resume、actual lock order/reread；fixture-constructed = `fixtures/inverses.json` 的 inverse/settlement/intent spec 与窗口参数。
- **(4) 期望 PG 行态**：crash checkpoint 必须逐行等于第 (2) 部分 baseline：consumed={x[1]..x[k]}，next x[k+1] 与剩余 suffix 全 pending，`recomputed_consumed_prefix=k`，被杀 tx 的 settled/consumed/prefix/journal/control_settled 全部回滚。恢复只允许以下 delta：next intent `dispatched→settled`；next inverse `pending→consumed` 且 `consumed_in_tx` 在 k0/k1/k2 分别精确为 `retire-W8W-06-k0`/`retire-W8W-06-k1`/`retire-W8W-06-k2`；episode prefix `k→k+1`；retire_journal +1 行 consumed；control_journal +1 行 `control_settled`。最终 authoritative multiset 为 prefix k+1 的同一状态形状，pending suffix 为原 suffix 去掉 next 后的剩余身份集（k=n-1 时为空）；debt/reconcile_journal 仍 0，不得新增其他 audit 行。
- **(5) 恢复过程**：新连接 → observer 按 `ORDER BY seq DESC` 重算 exact prefix → authority-first 锁 + post-lock reread → 消费 x[k+1] 恰好一次（同一 inverse/intent 身份、settlement 不重复、`consumed_in_tx` 唯一）；停在 prefix k+1，不越界消费 terminal 点。
- **(6) 证据引用**：`cases/W8W-06-k0.json`、`cases/W8W-06-k1.json`、`cases/W8W-06-k2.json` —— kill 证据包、DESC prefix 重算表、consumed/pending 身份集合、逐表 baseline/checkpoint/final counts、resume delta、W1 公共字段。
- **(7) 判据**：PASS = 每 k 的 checkpoint consumed 集恰为 DESC prefix、next=x[k+1] pending、resume 后 prefix=k+1 且剩余 suffix 精确；valid FAIL/反证 = 任何洞序/错序/重复消费/丢失逆/越界 terminal consumption；missing/incomplete = 任一 k=0,1,2 缺失、`window_miss`/`kill_unverified`/缺字段。
- **派生对抗 probe（精确适用域）**：(a) duplicate-consumption —— 仅 k≥1 时，对 x[1..k] 重发 retirement，必须 typed 拒绝且所有表零写入；(b) out-of-order —— 仅 k≤n-2（n=3 即 k=0,1）时尝试 x[k+2] 而 x[k+1] pending，必须 `blocked_out_of_order` 且所有表零写入。k=0 无 duplicate probe，k=n-1 无 out-of-order probe，不得生成 terminal consumption 用例。

### W8W-07 terminal prefix k=n / close-window kill（W8-03 末尾，B2 最终纠正）

- **(1) 注入点/目标**：k=n=3 terminal prefix；x[1..3] 全部 consumed、pending suffix=∅，selector 输出 `CLOSE_OR_CONFIRM_L_UNLOAD`；随后 close tx 在 `pg_sleep` 中（pre-commit）SIGKILL。
- **(2) 前置/baseline**：精确 fixture 为 `fixtures/inverses.json#/cases/W8W-07-k3`；authority/pin 各 1 行，episode=`Unloading`/sealed/`inverse_count=3`/`consumed_prefix=3`/`close_receipt_id=NULL`，effect/receipt 各 1 行，inverse x[1]=seq3、x[2]=seq2、x[3]=seq1 全 consumed，retire_journal 恰 3 行 consumed，compensation_intent 恰 3 行 `settled`，control_journal 恰 12 行（每逆 planned/claimed/dispatched/settled），debt/reconcile_journal 0 行。
- **(3) 事实分区**：runtime-produced = selector terminal 输出、kill、回滚、close reissue、actual lock order/reread；fixture-constructed = close receipt id `close-W8W-07-k3` 与窗口参数。
- **(4) 期望 PG 行态**：crash checkpoint 必须逐行等于第 (2) 部分 baseline：full descending consumed set={x[1],x[2],x[3]}、pending suffix=∅、prefix=3、episode 仍 `Unloading`、`close_receipt_id=NULL`。恢复仅允许 episode `Unloading→Closed` 且 `close_receipt_id=close-W8W-07-k3`；不得新增 retire_journal/control_journal/compensation_intent/debt/reconcile_journal，不得消费任何 inverse。最终 authoritative multiset 与 baseline 相同，仅 episode 两列按上述值变化。
- **(5) 恢复过程**：新连接 → authority-first close/confirm 锁 + post-lock reread full consumed set/empty pending suffix/无阻塞 → 重发独立 close tx 恰好一次 → `Closed`；不再调用 consumption。
- **(6) 证据引用**：`cases/W8W-07-k3.json` —— kill 证据包、`CLOSE_OR_CONFIRM_L_UNLOAD` selector 输出、逐表 baseline/checkpoint/final counts、close_receipt_id 唯一性、W1 公共字段；无 kill 正对照为 `cases/W8W-07-positive.json`（同 baseline，仅 episode Closed 差量）。
- **(7) 判据**：PASS = terminal full DESC consumed set + empty pending suffix + selector 输出正确 + 单 close/Closed；valid FAIL/反证 = 在 terminal 点试图继续 consumption、pending suffix 非空、双 close、状态腐败；missing/incomplete = k=n 格缺失、`window_miss`/`kill_unverified`/缺字段。

### W8W-08 settle-COMMIT response loss（Q-new-Z5-8/TB4.15 向量）

- **(1) 注入点/目标**：retirement tx 的 COMMIT 已确认成功，harness 丢弃 response 当作 unknown；不调第二次 dispatch。
- **(2) 前置/baseline**：x[1] 的 retirement tx 已 committed（settlement+consumed+progress+journal 原子落地）。
- **(3) 事实分区**：runtime-produced = 调和证据（只凭 PG 行）；fixture-constructed = 「丢弃」动作。
- **(4) 期望 PG 行态**：x[1] 行态不变（`consumed`、`consumed_in_tx` 原值）、prefix=1 不重进；audit-only delta：reconcile_journal 一行 `adopt_committed`。
- **(5) 恢复过程**：新连接调和原 identity → adopt；对抗 probe：调和前尝试 re-dispatch 必须被 harness 规则拒绝。
- **(6) 证据引用**：`cases/W8W-08.json` —— adopt basis、零 delta 对账、re-dispatch 拒绝记录、`attempts_started_after_unknown=0`。
- **(7) 判据**：PASS = adopt + 零退休 delta；valid FAIL/反证 = 二次派发/重复 settlement/prefix 重进；missing/incomplete = 缺字段。

### W8W-09 unknown retention 保持（W8-04，B5 frozen a/b）

- **(1) 注入点/目标**：两个冻结子向量 —— (a) `W8W-09a`：observer 导出进行中 SIGKILL 相关真实 backend，导出真实失败/连接断裂；(b) `W8W-09b`：无 kill，fixture 配置使 export completeness proof 精确截断为 `retention_completeness_truncated`。两者都必须导致 `unknown_blocked`，不得互相替代。
- **(2) 前置/baseline**：精确 fixture 分别为 `fixtures/executions.json#/cases/W8W-09a` 与 `fixtures/executions.json#/cases/W8W-09b`。两者 11 表 baseline 均为 authority 1/pin 1/episode 1/effect 1/receipt 1/inverse 3/retire_journal 0/compensation_intent 0/control_journal 0/compensation_debt 0/reconcile_journal 0；episode 均 `Active`/unsealed/`inverse_count=3`/prefix=0，inverse seq1..3 全 pending。精确身份：(a) authority 主键 `fiber_id=fiber-W8W-09a`、pin `pin-W8W-09a`、episode `(fiber-W8W-09a, ep-W8W-09a)`、effect `eff-W8W-09a-a1`、receipt `rcpt-W8W-09a-a1`、inverses `inv-W8W-09a-s1`/`inv-W8W-09a-s2`/`inv-W8W-09a-s3`；(b) authority 主键 `fiber_id=fiber-W8W-09b`、pin `pin-W8W-09b`、episode `(fiber-W8W-09b, ep-W8W-09b)`、effect `eff-W8W-09b-a1`、receipt `rcpt-W8W-09b-a1`、inverses `inv-W8W-09b-s1`/`inv-W8W-09b-s2`/`inv-W8W-09b-s3`。
- **(3) 事实分区**：(a) 的 backend kill、连接断裂、导出错误、reconcile/debt 写入是 runtime-produced；(b) 的 completeness 截断是 fixture-constructed，runtime 仍实测导出不完整、`unknown_blocked` 决策与 debt/journal 行。证据分区不得混为一谈。
- **(4) 期望 PG 行态**：authoritative 11 表逐行保持第 (2) 部分 baseline。唯一允许 audit-only deltas：(a) `w8_reconcile_journal` 恰好 1 行 `rec-W8W-09a-unknown`（`execution_id=exec-W8W-09a`、`attempt=1`、`decision=unknown_blocked`、basis reason=`observer_backend_kill_during_export`）+ `w8_compensation_debt` 恰好 1 行 `debt-W8W-09a-unknown-s3`（`fiber_id=fiber-W8W-09a`、`episode_id=ep-W8W-09a`、seq=3、kind=`unknown`、status=`unresolved`）；(b) `w8_reconcile_journal` 恰好 1 行 `rec-W8W-09b-unknown`（`execution_id=exec-W8W-09b`、`attempt=1`、`decision=unknown_blocked`、basis reason=`retention_completeness_truncated`）+ `w8_compensation_debt` 恰好 1 行 `debt-W8W-09b-unknown-s3`（`fiber_id=fiber-W8W-09b`、`episode_id=ep-W8W-09b`、seq=3、kind=`unknown`、status=`unresolved`）。两格 compensation_debt 均为**必需**，不得为 0 或 2 行；retire_journal/compensation_intent/control_journal 禁止新增，effect/receipt/inverse/episode/authority/pin 零 delta。final authoritative multiset=baseline；audit counts 精确为 reconcile_journal=1、compensation_debt=1，其他 audit=0。
- **(5) 恢复过程**：恢复后的健康 cluster 上新连接 authority-first reconcile，写上述精确 decision/debt 后保持 blocked；不 retry、不 failure-settle、不 resolve debt、不发起第二个 resolution case。若 decision/debt 写入失败，case 为 evidence-incomplete。
- **(6) 证据引用**：`cases/W8W-09a.json`/`cases/W8W-09b.json` —— 各 fixture ref、(a) kill/export error 或 (b) fixture truncation proof、精确 decision/debt 行、逐表 baseline/final counts与 identities、`attempts_started_after_unknown=0`、W1 公共字段。
- **(7) 判据**：PASS = 各格 typed unknown + 恰好 1 reconcile + 恰好 1 unresolved debt + 零 authoritative delta + no retry；valid FAIL/反证 = 降级 not_committed、retry、debt 0/2 行、decision/basis 身份错误、clone 身份产生非零 `target_delta`；missing/incomplete = fixture ref、runtime/fixture 分区、decision/debt 行、逐表 counts/identities或七段字段缺失。

### W8W-10 half-write 不可能性（atomicity 对抗向量，B5 frozen m1/m2/m3）

- **(1) 注入点/目标**：三个独立 pre-commit midpoint —— `W8W-10-m1` 在 effect INSERT 后、receipt INSERT 前 `pg_sleep`+SIGKILL；`W8W-10-m2` 在 effect+receipt INSERT 后、首个 inverse INSERT 前 `pg_sleep`+SIGKILL；`W8W-10-m3` 在 effect+receipt+inverse seq1 INSERT 后、inverse seq2 INSERT 前 `pg_sleep`+SIGKILL。三格都杀死真实执行 backend，均无 COMMIT。
- **(2) 前置/baseline**：精确 fixture 分别为 `fixtures/executions.json#/cases/W8W-10-m1`、`fixtures/executions.json#/cases/W8W-10-m2`、`fixtures/executions.json#/cases/W8W-10-m3`。每格 11 表 baseline 均为 authority 1/pin 1/episode 1，其余 8 表全 0；episode 为 `Active`/unsealed/`inverse_count=0`/prefix=0/`close_receipt_id=NULL`。精确身份：m1 authority 主键 `fiber_id=fiber-W8W-10-m1`、pin `pin-W8W-10-m1`、episode `(fiber-W8W-10-m1, ep-W8W-10-m1)`；m2 authority 主键 `fiber_id=fiber-W8W-10-m2`、pin `pin-W8W-10-m2`、episode `(fiber-W8W-10-m2, ep-W8W-10-m2)`；m3 authority 主键 `fiber_id=fiber-W8W-10-m3`、pin `pin-W8W-10-m3`、episode `(fiber-W8W-10-m3, ep-W8W-10-m3)`。
- **(3) 事实分区**：fixture-constructed = 三个 case 的 envelope/input_hash/inverse specs、midpoint 与窗口参数；runtime-produced = 实际 INSERT 进度、SIGKILL、crash recovery、全表导出、reconcile 与 retry 行。
- **(4) 期望 PG 行态**：每个 crash checkpoint 必须逐行等于第 (2) 部分 baseline，effect/receipt/inverse/episode 执行行全部回滚；不存在 adopt 分支。唯一允许 audit-only delta 是 `w8_reconcile_journal` 恰好 1 行：m1=`rec-W8W-10-m1-not-committed`（`execution_id=exec-W8W-10-m1`、`attempt=1`、`decision=not_committed_clean_retry`）、m2=`rec-W8W-10-m2-not-committed`（`execution_id=exec-W8W-10-m2`、`attempt=1`、`decision=not_committed_clean_retry`）、m3=`rec-W8W-10-m3-not-committed`（`execution_id=exec-W8W-10-m3`、`attempt=1`、`decision=not_committed_clean_retry`）；`w8_compensation_debt` 三格均明确禁止，其他 audit 表禁止新增。attempt+1 retry 后 final authoritative multiset 每格均为 authority 1/pin 1/episode 1/effect 1/receipt 1/inverse 3/retire_journal 0/compensation_intent 0/control_journal 0/compensation_debt 0/reconcile_journal 1；episode 为 `Active`/unsealed/`inverse_count=3`/prefix=0。精确 final 身份：m1 effect=`eff-W8W-10-m1-a2`、receipt=`rcpt-W8W-10-m1-a2`、inverses=`inv-W8W-10-m1-s1`/`inv-W8W-10-m1-s2`/`inv-W8W-10-m1-s3`；m2 effect=`eff-W8W-10-m2-a2`、receipt=`rcpt-W8W-10-m2-a2`、inverses=`inv-W8W-10-m2-s1`/`inv-W8W-10-m2-s2`/`inv-W8W-10-m2-s3`；m3 effect=`eff-W8W-10-m3-a2`、receipt=`rcpt-W8W-10-m3-a2`、inverses=`inv-W8W-10-m3-s1`/`inv-W8W-10-m3-s2`/`inv-W8W-10-m3-s3`；三格 inverse 全 pending，reconcile_journal 各恰为上述唯一行。
- **(5) 恢复过程**：新连接全量导出确认 checkpoint=baseline → authority-first reconcile 写精确 not_committed 行 → attempt+1 新顶层事务完整 retry 恰好一次；不 adopt、不 write debt、不二次 retry。
- **(6) 证据引用**：`cases/W8W-10-m1.json`、`cases/W8W-10-m2.json`、`cases/W8W-10-m3.json` —— 各 fixture ref、midpoint/kill 证据包、逐表 baseline/checkpoint/final counts与 identities、FK/约束负证据、唯一 reconcile 行、W1 公共字段。
- **(7) 判据**：每格 PASS = checkpoint 全零执行行 + 恰好 1 行 not_committed reconcile + debt=0 + final multiset 精确；valid FAIL/反证 = 任何 half-written 行、adopt 分支、缺失/多余 reconcile 行、任何 debt 行、duplicate effect；missing/incomplete = 任一 m1/m2/m3 缺失、`window_miss`/`kill_unverified`、fixture ref/逐表 counts/identities/七段字段缺失。

### W8W-11 supplementary：host-process kill（非 P5、不进覆盖矩阵会计，B5 frozen）

- **(1) 注入点/目标**：杀外部 harness 宿主进程（模拟 client death），**不是 PostgreSQL backend**；证据必须标注 `not_backend_kill=true`、`p5_accounting=excluded`。
- **(2) 前置/baseline**：精确 fixture=`fixtures/executions.json#/cases/W8W-11`。11 表 baseline：`w8_authority` 1 行，主键 `fiber_id=fiber-W8W-11`（`authority_digest=auth-digest-W8W-11`）；`w8_fiber_pin` 1 行 `pin-W8W-11`（同一 fiber/episode）；`w8_episode` 1 行，主键 `(fiber-W8W-11, ep-W8W-11)`（`Active`/unsealed/`inverse_count=3`/prefix=0/`close_receipt_id=NULL`）；`w8_effect` 1 行 `eff-W8W-11-a1`；`w8_receipt` 1 行 `rcpt-W8W-11-a1`；`w8_inverse` 3 行 `inv-W8W-11-s1`/`inv-W8W-11-s2`/`inv-W8W-11-s3` 全 pending；`w8_retire_journal`/`w8_compensation_intent`/`w8_control_journal`/`w8_compensation_debt`/`w8_reconcile_journal` 均 0 行。
- **(3) 事实分区**：fixture-constructed = 上述 exact baseline 与 host 启动参数；runtime-produced = host 进程死亡、PG 新连接 pre/post 导出、harness restart 后的只读重建；不得把 host death 标为 backend crash。
- **(4) 期望 PG 行态**：host kill 前后与 restart 后 11 表必须逐行等于第 (2) 部分 baseline，所有 counts/identities 不变；允许的 audit-only delta=∅，即 retire_journal/compensation_intent/control_journal/compensation_debt/reconcile_journal 全部必须为 0，effect/receipt/inverse/episode/authority/pin 零 delta。final authoritative multiset 与 baseline 完全相同。
- **(5) 恢复过程**：重启 harness → 新连接只读重建状态视图；不 reconcile、不 write debt/journal、不 retirement、不 close、不产生新 effect。
- **(6) 证据引用**：`cases/W8W-11.json` —— fixture ref、host pid/start/退出信号、`not_backend_kill=true`、`p5_accounting=excluded`、逐表 baseline/final counts与 identities、pre/post hashes。
- **(7) 判据**：PASS（仅 supplementary）= exact baseline 零漂移 + audit rows=0 + 只读重建一致；valid FAIL/反证 = 任何 PG 行变化、任何 audit 行、声称 backend kill、重复 effect；missing/incomplete = fixture ref、逐表 counts/identities、进程证据或七段字段缺失。**此窗口永不能满足任何 P5 最低证据要求，matrix.py 在 P5 会计中显式排除。**

---

## 5. P5 反证向量覆盖矩阵

| 反证向量 | 覆盖窗口 | 正向证据 | 对抗证据 |
|---|---|---|---|
| 重复效果 | W8W-01/02/02C/03/08/09 | exactly-once multiset 对账 | 重复插入被 UNIQUE 拒绝 + `idempotency_conflict` typed rejection + unknown 不 retry probe |
| 重复补偿/double-send（pre-dispatch） | W8W-00/00B | 单次 send counter=1、intent 身份保持 | crash 窗口 zero send + revalidation blocked 零 send |
| 丢失 receipt/inverse | W8W-01/06/10 | all-or-nothing 行导出 | 中点 kill 零部分残留 |
| unknown 自动重试 | W8W-02/08/09 | `attempts_started_after_unknown=0` 全矩阵 | re-dispatch probe 被拒 |
| half-written effect/receipt | W8W-10 | 原子性行导出 | 多中点 kill |
| replay/重建分歧（含 idempotency conflict、DESC 序） | W8W-02C/03/05/06/07 | adopt 零 delta + recompute prefix 与 episode 对账一致 | same-key/different-hash rejection + prefix 矩阵精确并集 `W8W-06 k=0..n-1` ∪ `W8W-07 k=n` + 错序/重复消费 probe |
| backend crash 残留 | W8W-00/01/02/05/06/07/10 | postmaster log crash recovery + 行导出一致 | 真实 SIGKILL 每窗口至少一次命中 |

最低证据规则：每行必须至少一个 positive 且至少一个真实跑过的 adversarial；缺任一则该命题证据 `missing` ⇒ gate 不得 PASS。**W8W-11 不出现在本表任何一行，也不得被引用为满足证据的窗口。**

---

## 6. Gate 合同（Lane E，coordinator-only）

### 6.1 权威命令与 token

```bash
PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/w8/run_checks.py
```

- exit 0 + `RESULT PASS` + token `pass_w8_crash_matrix_spike_only_not_production`。
- INCOMPLETE/红：exit 1，无 token，无 handoff。
- 无 CLI 参数；matrix 固定；`W8_DRY_RUN=1` 仅写 `.build/dry-evidence`（对齐 W7 惯例）。

### 6.2 case matrix、family counts 与七段式 evaluator（B5）

matrix.py 固定注册全部 case（prefix 矩阵 + probes + positive controls + writer/CLI controls，预计 30–40 个），family count 校验防漏跑。**prefix family 精确计数（n=3）**：W8W-06 恰 3 格 `W8W-06-k0`/`k1`/`k2`（k=0..n-1），W8W-07 恰 1 格 `W8W-07-k3`（k=n），并集恰为 k=0..n 共 4 格；不得注册 terminal k 的 W8W-06 case 或任何零长度 pending-suffix consumption case。**B5 frozen family 精确计数**：W8W-04=1、W8W-09a/b=2、W8W-10-m1/m2/m3=3、W8W-11=1（后者 supplementary）。**evaluator 合同**：每个 case 证据文件必须完整携带 —— 七段式字段（injection/preconditions/provenance_partition/expected_row_state/recovery/evidence_refs/criteria_verdicts）+ W1 公共字段 + runtime/fixture 分区标注；**任一字段缺失、为空或为占位符，evaluator 一律判该 case `incomplete`，计入 missing evidence，不得默认为 PASS**。W8W-11 在 matrix 注册中标 `p5_accounting=excluded`，family count 单独统计，不进最低证据会计。

### 6.3 handoff

仅 green 写 `v26/w8/handoff/<run-id>.json`：`status=gate_green_pending_independent_review`、`production_authorized=false`、`w8_release_created=false`、summary hash、protected-input before/after hash。然后独立 review；review PASS 后收尾工件（README run 索引、conformance matrix、deviation ledger）更新，方为一个里程碑完成。

### 6.4 invalid/miss 计数纪律（吸取 DEF-W3-R04）

`window_miss` / `kill_unverified` / `export_incomplete` / `field_incomplete` 全部显式计数并进 summary；任何窗口零命中 ⇒ 对应反证向量证据 missing ⇒ gate 红。不允许「跳过即不存在」。

### 6.5 protected inputs

W5/W7 源码与证据、contracts、W3/W4/W5/W6 全部文件进 protected-inputs before/after hash 清单，证明 W8 只读未改。

---

## 7. Open-gap 处置登记

### 7.1 全部 carried-open（W8 不触及）

`V26-INT-MISS-01`（global/table freshness）、`02`（dealloc/RSS）、`03`（diagnostic serialization accounting）、`05`（wasmtime post-trap/KR 偏差）、`W6-MISS-02..09`：carried-open，pass-by-citation 禁止，summary 中逐条列出。

### 7.2 V26-INT-MISS-04：partial advance，不关闭

W8 的 crash-pod 逐 case 即时落盘 + postmaster log 摘录复制是对「crash-time evidence 留存」的有限推进，但：transactional multi-file complete-summary 未实现、harness 自身崩溃仍 INCOMPLETE。处置：`partially_advanced_not_closed`，deviation ledger 写明具体推进点与残余开口。

### 7.3 W8 新增开口（预期）

- `W8-MISS-01`：in-backend wasm executor 不存在，本 spike 不证明 guest 执行中 backend 崩溃的 wasm 层语义；
- `W8-MISS-02`：COMMIT in-flight kill 的 committed/rolled-back 分支不可控，两分支未必同 run 双命中；
- `W8-MISS-03`：fixture-constructed inverse/settlement/intent 语义与 fake executor send，非生产补偿执行器；
- `W8-MISS-04`：单 backend/单 postmaster scratch，非多连接并发 crash 矩阵。

---

## 8. 实施顺序（Orchestrate 派工序）

1. **Lane A+B 并行**：harness db/pq wrapper + w8.sql + fixtures（含 intents provenance）；窄验证：scratch cluster 起停 + schema load + fixture seed + authority/lock 顺序 smoke。
2. **Lane C**：kill.py 先做**独立窄验证脚本**（非 gate）：手动跑通一次 mid-tx kill + recovery，证明机构可行后再继续 —— 最大风险点先消减（2026-12-08 throwaway probe 已正面实证，见 §3.4）。
3. **Lane C**：executor/retire/fake_executor driver + 窗口控制 + intent 生命周期 + authority-first 锁序。
4. **Lane D**：observer/reconcile/evidence writer（含 DESC prefix 重算、idempotency conflict 分支）。
5. **Lane E**：matrix + 七段 evaluator + run_checks 集成；逐窗口窄验证；全矩阵 dry run。
6. 一次权威 gate；红则修，绿则 handoff。
7. 独立 review → 收尾工件（README/conformance/deviation ledger）→ 按 AGENTS.md 单里程碑 commit + push（按路径逐项 add，不 amend，不 force）。

每一步红/崩溃即停：不写 closeout、不 commit。

---

## 9. 风险与权衡

| 风险 | 缓解 |
|---|---|
| postmaster 对 SIGKILL backend 的 crash recovery 行为不稳定 | 已被 throwaway probe 正面实证；Lane C 窄验证先行；log 辨认失败即 `kill_unverified` 显式红 |
| COMMIT in-flight 窗口物理上极窄难命中 | COMMIT 独立消息 flush + 重试上限 5 次 + 如实 miss 计数；W8W-03/08 用确定性逻辑丢失对照补足证据链 |
| copied PostgreSQL copy 耗时 | 对齐 W5/W7 既有成本；单 cluster + 每 case 独立 fixture 身份行级隔离；crash case 后第一个动作是全量行导出对账（本身即额外正向证据） |
| intent/dispatch 生命周期膨胀 scope | 仅限 B1 要求的最小三 tx + settle 收尾；acquisition/admission 仍出范围 |
| DESC 退休序与 W5 fixture 差异误解 | schema/observer/evaluator 三处独立重算 consumed 身份集合，互为交叉验证 |
| fixture 与 runtime 混淆 | 证据 schema 强制 `runtime_produced`/`fixture_constructed` 分区键，缺失即 case incomplete |

---

## 10. 决策日志

- D1：测试对象 = 事务边界恢复语义，非 in-backend wasm 崩溃 —— 因为后者组件不存在；诚实标注替代（§2.2）。
- D2：复用 W5 harness（import）而非复制代码 —— 与 W7 一致；W5/W7 文件进 protected inputs。
- D3：inverse 语义取 W5 三状态 + debt 分离，不取 W4 `compensated_unknown` 为权威状态。
- D4：单 cluster + case 行隔离；不每 case 新 cluster（成本），代价是顺序对账要求（§9）。
- D5：`compensated_unknown`/acquisition/admission 全部出范围（A11b）。
- D6：context_builder MCP 路由不可用（discovery finished without its MCP route）—— v1 计划基于直接证据读取 + 只读 probe 的降级路径构建，已如实披露；v1 的独立 review 已完成（FAIL）并由 v2 修订闭环。
- **D7（v2/B2）**：退休消费顺序纠正为继承的 TB4.9 `ORDER BY seq DESC` 状态机：seq 前向分配（program order），sealed retirement 严格降序；`recomputed_consumed_prefix` 同步改为 DESC 链长重算；拒绝 narrower non-contract-aligned 替代方案。
- **D8（v2/B4）**：采用 contract-aligned 首选方案 —— 新增 `w8_authority` scratch 行，authority `FOR UPDATE` 永远是执行/retirement/dispatch/settle/reconcile/close 的第一锁，post-lock reread 强制；不采用 simplified single-writer 免责声明。
- **D9（v2/B1）**：pre-dispatch 覆盖以真实 backend kill + durable PLANNED/CLAIMED 行实现；外部 send 由 fake executor counter 模拟（W5 lane_b 手法），send 语义标注 fixture-constructed、counter delta 实测 runtime-produced；W8W-11 不作此窗口覆盖。
- **D10（v2/B3）**：`idempotency_conflict` 进入 reconcile journal 词汇表（而非另建表），因为 basis_json 已能承载双方 hash 的 typed 证据。
- **D11（v2/B5）**：全部窗口七段式；evaluator 缺字段即 incomplete；W8W-11 注册为 `p5_accounting=excluded`。
- **D12（v3/B2）**：prefix crash 矩阵拆分为 W8W-06 `k=0..n-1`（next=x[k+1]、pending suffix 非空）与 W8W-07 `k=n`（full DESC consumed、empty pending suffix、`CLOSE_OR_CONFIRM_L_UNLOAD`/close reissue）；删除 terminal consumption 与零长度 pending-suffix 错误预期，证据 ID 与 family counts 同步。
- **D13（v3/B5）**：冻结 W8W-04、W8W-09a/b、W8W-10-m1..m3、W8W-11 的 exact fixture JSON pointers、11 表 baseline/final counts 与 identities；逐格枚举唯一允许的 reconcile/debt audit 行，取消 generic baseline 与条件式 debt 占位。
