# v26 W4 · 权威行锁与逆账本 Deep Plan（RepoPrompt 版）

日期：2026-12-05 · 状态：**Deep Plan / 待 Orchestrate** · 性质：spike-grade 验证计划，**不是生产实现或生产启用批准**

权威输入限于：`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`；`docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` §3.4/§3.7 W4/§3.9 W4/§3.10；`v26/contracts/transaction-boundary-v1.md` v0-draft + `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` owner-decision addendum；`v26/contracts/schema/logical-schemas-v2.md`。W2/W3 只作 fixture/harness/evidence 写法参照。本文不修改这些权威输入。

---

## 0. 执行摘要

W4 要在一个 scratch PostgreSQL 18.4、spike-only 的组合面物理模型中验证三件事：

1. **写面封闭**：`FiberRegistry`、`Episode`、目标/生命周期推进、`InverseLedger`、effect/progress、receipt/intent 等 W4 用到的逻辑载体被映射为显式物理写面；普通 SQL caller 对直接关系、可写视图/rules、触发器、schema CREATE/ownership/default-privilege 路径、SECURITY DEFINER 函数、fixture 注入器等可达写入口无旁路写。
2. **权威在 PG 行内**：权威写入口按合同先取 `CordisAuthority` 或按 `InvokeRootTx` 形状先取 consumer `Episode FOR SHARE`，锁后重读；并发驱动必须用等待边、tuple 坐标和 COMMIT/ROLLBACK 两种释放调度证明 B/C 没有在锁前使用旧事实。
3. **逆账本精确**：seal 扫描 acquisition 与 compensation 两类 intent；seal 后消费按同一 `(fiber,episode)` 内 `seq DESC` 的位置前缀，不按 sequence 最大值或 numeric contiguity；补偿前按 stable target key 锁目标并比较 `owner_effect_id`/版本/观测域/`input_hash`/descriptor 身份；失败写 `inverse_failed` 并阻塞，结构损坏输出 `CORRUPT_STOP`。

`logical-schemas-v2` 明确不定义 fiber registry、逆账本、pin/episode/target 表、生命周期规则、RLS/GRANT、触发器、函数或生产迁移框架（`v26/contracts/schema/logical-schemas-v2.md:37-43`）。因此本计划只能设计 **spike-local physical binding**，用来验证事务/锁/证据机制；它不是合同 schema，也不是 production composition-plane 设计。

**Done when**：`uv run --frozen python v26/w4/run_checks.py` exit 0，stdout 末尾 `RESULT PASS`；W4-01/W4-02/W4-03/W4-04 矩阵全部必需硬 cell 为 pass；`uncovered_write_surfaces / unauthorized_accepted / unauthorized_committed_delta / writes_without_required_lock / unexplained_committed_rows` 全部为空；COMMIT 与 ROLLBACK 两调度各有足够 valid iterations；逆账本正例、并发消费、seal、身份不符、前缀缺口/逆序/重复消费证据完整；README、conformance matrix、deviation ledger、W5 machine handoff 已更新。

---

## 1. 范围与不授权边界

### 1.1 范围内

1. 设计并实现 spike-local schema、角色、权限、受控写入口、fixture 与 corruption injector。
2. 机检写面覆盖：直接 DML、sequence 使用、可写视图/rules/triggers、函数 EXECUTE（特别是 SECURITY DEFINER）、fixture-only 写入口、FK 隐式写行为。
3. 锁协议实测：`CordisAuthority` singleton 行、consumer `Episode FOR SHARE`、lifecycle/seal/consumption 的 `Episode FOR UPDATE`、inverse row lock、`EffectTarget` stable key 升序锁、锁后重读。
4. 并发驱动：受信 backend A/B/C、屏障、`pg_blocking_pids` 等待边、`pg_locks`/`pg_stat_activity` 时间序列、COMMIT 与 ROLLBACK 两调度。
5. 逆账本原语：forward effect + inverse append、seal/defer、按位置前缀选择、身份校验、原子成功消费、普通失败 `inverse_failed`、幂等 consumed retry、结构损坏检测。
6. 证据 harness、四态矩阵、gate、W5 机器可读 handoff。

### 1.2 明确不授权

本目录、证据与 gate green **不授权**：

1. 生产实现/启用、合同升版或修改 `v26/contracts/**` / `v26/designs/**`。
2. 把 spike schema 名、列、角色、函数、digest 公式、authority scope、fixture 身份解释为生产 composition schema 或生产 API。
3. 声称完整 `RetirementTx`/`CompensationSpan`、A→B→C 退役反例、最终 L-Unload、repair/isolation/degraded close 已由 W4 关闭；这些归 W5/W8 或仍 missing。
4. 声称普通观察面在所有生产角色/组件下完全隔离；W4 只做 spike-local preliminary observation check。
5. 外部 IO、process/provider 外部补偿、retention/GC/archive/tombstone 语义。
6. 修改 `v26/w2/**`、`v26/w3/**`、`v26/z*/**`、根 `pyproject.toml`/`uv.lock` 或既有 plan；禁止联网安装依赖；Python 一律 `uv run --frozen`。
7. 在有打开数据库事务时写 evidence 文件或执行其他外部 IO。数据库 fixture 装载可发生在事务外；case 期间只允许 PostgreSQL 协议交互与内存屏障协调。

---

## 2. 权威语义冻结

1. **开放面**：v1 组合写入口仅向受信 host/pump 的 `CordisTxOwner` 会话开放；每个顶层事务至多一个逻辑根入口；普通任意 SQL caller 不开放直接写入口。`v26/contracts/transaction-boundary-v1.md:184-188`；OD-Z5-4 在 `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:84-86` 确认。
2. **锁后重读**：target/guard/episode/ledger 读取发生在取得 `CordisAuthority` 后；READ COMMITTED 下不得使用取锁前快照。`v26/contracts/transaction-boundary-v1.md:236`。
3. **锁序**：首发保守锁序为 `CordisAuthority`（需要时）→ episode/ledger → `EffectTarget` stable key 升序；不能预取全部 key 时 fail-closed，不得边执行边扩张锁集合。`v26/contracts/transaction-boundary-v1.md:403`。
4. **episode 入场**：库内稳态根步在步边界先对 consumer `Episode` 取 transaction-scoped `FOR SHARE` 再做准入读取；lifecycle/seal 在 authority 后对同一 episode 取 `FOR UPDATE`，从而排空已入场根步。inverse-bearing `InvokeRootTx` surrogate 在本 spike 中不得先取 authority，否则该 drain 形状不可测。`v26/contracts/transaction-boundary-v1.md:480`
5. **准入快照**：feed/zero-import 根步与 `ProcessIntentTx` 不得把 caller target、pin digest、provider lifecycle/retire-requested/sealed 拆成多个独立普通快照；须同一语句级快照或 REPEATABLE READ。`v26/contracts/transaction-boundary-v1.md:539`。
6. **seal**：退役回放前必须 `inverse_intake_sealed`；首个 Retirement/CompensationIntent 在 authority 后对 episode `FOR UPDATE`，扫描两类 intent 的 planned/claimed/dispatched/unknown；active/unknown 时只写 defer evidence，不得消费。`v26/contracts/transaction-boundary-v1.md:339`。
7. **LIFO 前缀**：seal 后固定 `seq DESC` 序列，合法 consumed 集只能是位置前缀；缺口/跳过/重复/外逆序是损坏，不得自动补洞；禁止从 sequence 或自增 id 最大值推断已提交前缀。`v26/contracts/transaction-boundary-v1.md:341-376`。
8. **所有权与原子性**：逆解释前锁 `EffectTarget` 并比较当前 owner/version/观测域与原 effect 身份；成功 compensation、`consumed`、progress 同事务；普通失败不写 consumed，`inverse_failed` 在同一顶层事务提交。`v26/contracts/transaction-boundary-v1.md:401-449`。
9. **owner overlay**：`inverse_failed` 不得跳过、删除、替换、伪装 consumed 或自动重试；`compensated_unknown` 不计入精确 consumed 前缀，除非同 identity 的 owner 授权/安全清偿/隔离证据完整持久化；分段期间普通观察者只能见 Unloading 或最终关闭，且每次消费/关闭前须在锁内重读。`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:62-80`。
10. **unknown 保守不变量**：unknown 永不自动重试/重放；缺失证据不证明未执行；未解除 inverse/compensation/unknown debt 不得 close。`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:42-48`。

---

## 3. 目标、非目标与执行索引

### 3.1 目标

1. 回答 W1 §3.9 W4 四问：哪些表/视图/函数/角色可写；如何证明同一权威行等待边与锁后事实；普通 caller/不合规受信调用/合法正对照如何比较；`seq` 在什么锁后分配以及 rollback/并发/缺口/序号间隔如何判定。`docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:277-283`
2. 提供 W5 可消费的 seal/inverse roster、前缀点、身份字段、锁序、缺口与 missing 清单。
3. 若存在可复现旁路写，按停止条件保留写面、角色、入口、锁点、已提交 PG 差量与调度证据。`docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:255-257`

### 3.2 非目标

不实现生产 runtime；不做完整退役回放；不做外部 compensation；不做 repair/isolation/degraded close；不做崩溃矩阵；不做 retention/GC；不关闭 production observation isolation；不改 contracts/designs。

### 3.3 Work items

| WI | 目标 | Done when | Key files | Dependencies | Size |
|---|---|---|---|---|---|
| WI1 | SQL schema/roles/fixture 冻结 | schema、权限、manifest、正/负 fixture 可在 scratch PG 重放 | `v26/w4/sql/**`、`v26/w4/fixtures/**` | 无 | L |
| WI2 | catalog/write-surface scanner | 能枚举直接/间接写路径、DDL 写面并识别每类 deliberate drift control | `v26/w4/harness/catalog_scan.py`、协调者授权写面 manifest、fixture manifest | WI1 | M |
| WI3 | 并发驱动 | A/B/C barrier、等待边/tuple 坐标、COMMIT/ROLLBACK 两调度可重复 | `v26/w4/harness/concurrency.py`、libpq adapter | WI1+WI2 | L |
| WI4 | inverse/seal comparator | forward/seal/consume/corrupt/identity/retry 矩阵机器比较 | `v26/w4/harness/inverse_matrix.py`、SQL entrypoints | WI1 | L |
| WI5 | evidence/gate/closeout | `run_checks.py` authoritative gate、summary/handoff/README/reviews | `v26/w4/run_checks.py`、`v26/w4/harness/evidence.py`、收尾 docs | WI1–WI4 | M |

---

## 4. 三条 lane 与路径所有权

| 物理路径 | lane | 内容 | 所有权 |
|---|---|---|---|
| `v26/w4/sql/**` | A | spike DDL、roles/grants、PL/pgSQL entrypoints、leaf writers、SQL fixture templates | Lane A 独占 |
| `v26/w4/fixtures/**` | A | machine manifest、seed JSON/SQL、corruption fixture 参数、digest manifest | Lane A 独占 |
| `v26/w4/manifest/authorized_write_surfaces.json` | 协调者 | 计划冻结的授权写面闭集；Lane A manifest 必须与之精确一致 | 协调者独占 |
| `v26/w4/harness/pq_ctypes.py` | B | 自 W2/W3 模式复制/适配的 ctypes libpq 层；不加依赖 | Lane B 独占 |
| `v26/w4/harness/concurrency.py` | B | 多连接调度、屏障、等待边/tuple 坐标采集、COMMIT/ROLLBACK driver | Lane B 独占 |
| `v26/w4/harness/pg_scratch.py` | C | scratch PostgreSQL 18.4 复制/启动/停止（参照 W3） | Lane C 独占 |
| `v26/w4/harness/catalog_scan.py` | C | catalog/role/write-path 枚举与 drift control 比较 | Lane C 独占 |
| `v26/w4/harness/inverse_matrix.py` | C | seal/inverse/prefix/identity 比较器 | Lane C 独占 |
| `v26/w4/harness/evidence.py`、`matrix.py` | C | evidence schema、四态 cell、summary validator | Lane C 独占 |
| `v26/w4/run_checks.py` | C | 唯一 authoritative gate 入口 | Lane C 独占 |
| `v26/w4/evidence/**` | 运行产物 | per-run JSON、summary、index | 只能由 gate 运行写入 |
| `v26/w4/handoff/**` | 运行产物 | W5 机器可读 handoff | 只能由 gate 运行写入 |
| `v26/w4/README.md` | 协调者 | 运行方式、证据索引、missing 清单、lane 小节 | 协调者主干；lane 只追加各自小节 |
| `docs/reviews/v26-w4-conformance-matrix-2026-12-05.md`、`docs/reviews/v26-w4-deviation-ledger-2026-12-05.md` | 协调者 | 收尾矩阵与偏差台账 | 协调者独占 |

纪律：Lane A 不改 harness；Lane B 不改 SQL 语义或 comparator；Lane C 不改 SQL/fixture/concurrency driver；跨 lane 修改必须经协调者确认并写 deviation ledger。

---

## 5. Spike-only 物理绑定

### 5.1 角色模型

scratch postmaster 每次 gate 新建，角色固定但只存在于此 scratch 集群：

| 角色 | 类型 | 用途 | 必须没有的能力 |
|---|---|---|---|
| `w4_catalog_owner` | NOLOGIN | 拥有 schema/table/sequence/view/function；SECURITY DEFINER leaf writer owner | 不能登录；不是 runtime caller |
| `w4_owner` | LOGIN | 受信 host/pump/`CordisTxOwner` spike 替身；只允许 EXECUTE approved public entrypoints | 无直接 table DML、无 sequence usage、无 fixture injector EXECUTE |
| `w4_fixture` | LOGIN | setup/corruption control，只在 fixture/control case 使用 | 不得作为 W4-01/W4-02/W4-03 runtime trusted caller |
| `w4_caller` | LOGIN | 普通 SQL caller 负例 | 无写、无 approved entrypoint EXECUTE、无 sequence usage |
| `w4_observer` | LOGIN | 普通观察者；只能 SELECT public projection | 无 base table SELECT/DML/EXECUTE |
| `w4_auditor` | LOGIN | 权威恢复/审计读面；只读 base tables | 无 DML/EXECUTE |
| bootstrap superuser | harness infrastructure | setup/teardown/独立核对 | 不得充当 runtime owner/caller；其写能力单独分类，不纳入授权写面 |

PostgreSQL 函数默认 `EXECUTE` 授予 PUBLIC 是已知旁路风险：每个函数创建后必须显式 `REVOKE ALL ... FROM PUBLIC`，再按签名 grant。scanner 不得假设已做到。角色全部 `NOINHERIT`；不得把 `w4_owner`/`w4_fixture`/`w4_caller` 加为 `w4_catalog_owner` 成员。SELECT 授权闭集：`w4_observer` 仅 `w4public.episode_status`，`w4_auditor` 可 SELECT base tables，`w4_owner`/`w4_caller` 无 base-table SELECT；fixture 的锁探针只经 `w4probe_*` 函数。

### 5.2 Schema 与表

schema：`w4spike`；public projection schema：`w4public`。所有名字、scope、digest 公式、enum 字符串都带 spike-only 证据边界。**lock-critical spike 表不建外键**：PostgreSQL FK 会对被引用行取隐式 `FOR KEY SHARE`，会污染 TB5.8 显式 episode lock 的归因；membership 由入口在锁后显式验证，scanner 同时断言 baseline 无 FK/隐式锁来源。生产约束映射仍 missing。身份、状态、版本、digest、ownership、sequencing 列按适用性 `NOT NULL`；status/kind/result 用 CHECK 封闭集合；唯一性以表内 PK/UNIQUE 表达。不建 runtime trigger/rule/可写视图。fixture drift control 可在独立 transactional variant 中临时制造这些对象以验证 scanner 敏感性，随后 rollback。

| 物理对象 | 关键列（最小） | 合同映射 |
|---|---|---|
| `w4spike.cordis_authority` | `authority_scope text PK`、`creation_note text`；singleton CHECK `authority_scope='w4-spike-cordis'` | SD-Z5-01 lock anchor；不存 watermark，避免把 spike watermark 误当合同要求 |
| `w4spike.fiber_registry` | `fiber_id text PK`、`parent_fiber_id`、`retired boolean`、`target_digest text`、`target_version bigint` | FiberRegistry/target control |
| `w4spike.episode` | `(fiber_id,episode_id) PK`、`lifecycle_state`、`committed_view_digest`、`outcome jsonb NULL until close`、`inverse_intake_sealed boolean`、`episode_version bigint` | SD-Z5-02 |
| `w4spike.effect_target` | `target_key text PK`、`observed_domain text`、`owner_effect_id`、`owner_effect_version`、`payload_state`、`target_version` | SD-Z5-06 |
| `w4spike.effect_journal` | `(effect_id,effect_version) PK`、`fiber_id,episode_id,target_key,observed_domain,input_hash,descriptor_digest,before_owner_effect_id,before_owner_effect_version,before_state,after_state,program_order` | effect identity/before-after evidence |
| `w4spike.inverse_ledger` | `(fiber_id,episode_id,seq) PK`、`effect_id,effect_version,input_hash,descriptor_digest,descriptor_version,inverse_kind,status,failure_code,diagnostic jsonb,consumed_receipt_id` | SD-Z5-03；status ∈ `pending/consumed/inverse_failed/compensated_unknown` |
| `w4spike.lifecycle_progress` | `(fiber_id,episode_id,progress_index) PK`、`rule_id,tx_kind,step_key,result,receipt_id,observed_fact jsonb` | lifecycle/effect progress evidence |
| `w4spike.receipt_journal` | `receipt_id text PK`、`fiber_id,episode_id,step_key,input_hash,receipt_kind,diagnostic jsonb` | SD-Z5-08 subset |
| `w4spike.acquire_intent` | `(execution_id,attempt) PK`、`fiber_id,episode_id,idempotency_key,input_hash,fencing_token,settlement_status,evidence jsonb` | SD-Z5-05 subset for seal |
| `w4spike.compensation_intent` | `(execution_id,attempt) PK`、`fiber_id,episode_id,inverse_seq,idempotency_key,input_hash,fencing_token,compensation_status,evidence jsonb` | SD-Z5-11 PLANNED/intake subset；不实现 settle/control span |
| `w4spike.inverse_seq` | PostgreSQL sequence | allocation-only object；不得用于推断 committed prefix |
| `w4public.episode_status` | view：`fiber_id,episode_id,visible_state,final_outcome`；逐逆中间态不外露 | ordinary observer spike projection |

`StepCheckpoint`、`AdmissionState`、`PinC`、`CadLease/CadRelease` 不在 W4 物理绑定。原因分别为：retirement retry 可直接由 inverse stable key 验证；W4 不测完整 provider admission/pin/CAD；W5/W7 绑定。若 fixture 实际需要最小 projection，只能在 deviation ledger 登记后追加，不得静默扩张。

### 5.3 Runtime entrypoints

以下均为 `w4spike` 下 SECURITY DEFINER、由 `w4_catalog_owner` 拥有、`w4_owner` 按精确签名 EXECUTE 的 public transaction entrypoints；内部 leaf writer 不授予任何 LOGIN role EXECUTE。第一层 caller 约束是 PostgreSQL EXECUTE ACL 与 NOINHERIT 角色闭集；函数再记录 `session_user`/有效角色/隔离级作证据，禁止 dynamic SQL。每个入口在合同首锁成功后、任何写入前调用固定 key 的 `pg_try_advisory_xact_lock` 作为 transaction-scoped root-entry marker；第二个根入口因无法取得同一 xact advisory lock 而拒绝。该 marker 是锁面，不是数据写面；调用者提前持有它只会导致入口 fail-closed，不能绕过校验。首锁形状主要依赖写面封闭而不是不可靠的锁历史猜测：`w4_owner` 对 protected base tables 无 SELECT/DML/sequence/DDL 权限，也无 probe EXECUTE，因而不能自行预取受保护行锁；手工 `SELECT ... FOR UPDATE/SHARE`、`LOCK TABLE`、fixture probe 调用都作为负例。入口内部首锁顺序由静态 source digest 与动态 waiting-edge 共同核对，root marker 负责发现同 tx 第二根。

| 函数（逻辑名，签名以 Lane A freeze 为准） | 事务类型 surrogate | 写入 | 锁协议 |
|---|---|---|---|
| `w4ep_register_fiber` | LifecycleTx admin subset | fiber INSERT + progress/receipt | authority `FOR UPDATE` → 锁后检查 parent/scope |
| `w4ep_begin_episode` | LifecycleTx | episode INSERT + progress/receipt | authority → fiber row → episode identity check |
| `w4ep_change_target` | LifecycleTx | fiber target/version UPDATE + progress/receipt | authority → fiber `FOR UPDATE` → 锁后重读 target version |
| `w4ep_transition_unloading` | minimal L-Divert/L-Leave surrogate | episode lifecycle state Active→Unloading + progress/receipt；不消费逆 | authority → episode `FOR UPDATE` → 锁后按本节状态矩阵重读并单行 CAS |
| `w4ep_invoke_inverse_write` | inverse-bearing `InvokeRootTx` surrogate | effect_journal INSERT、effect_target INSERT/UPDATE、inverse_ledger INSERT、root receipt；**不写 lifecycle progress** | consumer episode `FOR SHARE`（不取 authority）→ 单快照 admission/seal check → distinct target keys ascending `FOR UPDATE` → 锁后重读；`nextval` 只在 key locks 后按 program order 调用 |
| `w4ep_process_intent_planned` | ProcessIntentTx subset | acquire_intent INSERT；不写 progress/receipt | consumer episode `FOR SHARE` → 单语句 admission snapshot → validate not retiring/sealed；不取 authority，对应 TB1.15 spike subset |
| `w4ep_compensation_intent_planned` | CompensationIntentTx PLANNED subset | compensation_intent INSERT 或 defer receipt/no-advance progress；不写 consumed，不执行外部 IO | authority → episode `FOR UPDATE` → require Unloading → seal scan/ensure 判定 → inverse row `FOR UPDATE` → descriptor target keys ascending `FOR UPDATE` → pending/input_hash/fence + PG-decidable ownership validation → 同事务 seal/PLANNED 写集 |
| `w4ep_consume_inverse` | RetirementTx inverse-consumption primitive（非完整 W5） | inverse_ledger UPDATE、effect_target UPDATE、progress/receipt；失败写 inverse_failed | authority → episode `FOR UPDATE` → require locked state `Unloading` → seal/ledger scan → inverse row `FOR UPDATE` → target keys ascending `FOR UPDATE` → ownership compare |

`w4ep_close_episode` 不在 W4 实现；最终 L-Unload 是 W5。W4 只用 selector 输出证明 suffix/close 应阻塞。`w4ep_transition_unloading` 是最小状态转移 surrogate，不声称完整 L-Divert/L-Leave/L-Raise 规则。

`w4ep_transition_unloading` 的 spike 状态矩阵冻结为：仅在锁后读到 `lifecycle_state='Active' AND inverse_intake_sealed=false AND outcome IS NULL` 时允许转换；UPDATE 必须带同一源状态 predicate 并断言 `row_count=1`。episode 缺失、已 `Unloading`、已关闭/退役、已 sealed、outcome 非空或并发后 stale state 均返回 `INVALID_STATE_TRANSITION` 且零 delta；W4 不把重复 transition 当幂等成功。PinC/relied guard 无 spike 表示，仍按 §13 missing；不得用这个最小 transition 声称完整退役准入已验证。

### 5.4 Fixture/control entrypoints

`w4fx_*` fixture/corruption injector 只授予 `w4_fixture`：用于注入前缀缺口、外逆序 consumed、重复 consumption 证据、`compensated_unknown`、owner mismatch、强制本地 inverse error。重复 consumption 的持久腐败形状冻结为两类：两个不同 `seq` 携带同一 `(effect_id,effect_version)`；或对同一 inverse identity 出现重复 consumed settlement receipt/progress。它们必须在写面 manifest 中分类为 `fixture_control`，不得被 `w4_owner`/`w4_caller` EXECUTE。合法 runtime path 不应能产生这些腐败状态；若合法 path 能产生，直接 fail。

`w4probe_lock_row(...)` 是 fixture-only 锁探针：在 fixture 控制连接上对指定 fiber/episode/inverse/target row 显式取约定模式行锁并保持事务打开，用于制造 downstream tier 等待边。它不写业务行，但因行锁能力必须列入 catalog inventory；runtime entrypoint 不得调用它。


---

## 6. 物理写面清单与 `uncovered_write_surfaces` 机检

### 6.1 初始写面清单（协调者 machine manifest 的语义下限）

“唯一入口”的落点是 **leaf writer + 外部 transaction entrypoint** 二元组：leaf writer 证明物理 DML 集中；外部 entrypoint 证明事务/锁上下文。Lane A 的 `fixtures/write_surface_manifest.json` 必须与协调者独占的 `v26/w4/manifest/authorized_write_surfaces.json` 精确相等；后者是 gate 的授权闭集，不由 Lane A 自证。

| 表/对象 | 操作 | 唯一入口（leaf writer / 外部入口） | 允许角色 | 首锁 | 后续锁 | 应不可达路径 |
|---|---|---|---|---|---|---|
| `cordis_authority` | row lock only，无 runtime DML | 无写入口；authority-class `w4ep_*` 只 `SELECT ... FOR UPDATE` | `w4_owner` 经函数 | `FOR UPDATE` on singleton | 视事务而定 | direct UPDATE/DELETE/INSERT by any runtime role |
| `fiber_registry` | INSERT | leaf `write_fiber_row` / `w4ep_register_fiber` | `w4_owner` | authority | parent/scope check | direct DML、unapproved function、view |
| `fiber_registry` | UPDATE target/version | leaf `write_fiber_target` / `w4ep_change_target` | `w4_owner` | authority | fiber `FOR UPDATE`、锁后重读 | ordinary caller、wrong-scope authority、stale expected version write |
| `fiber_registry` | UPDATE retired | none in W4 | none | — | — | all runtime roles；final retirement/close 归 W5 |
| `episode` | INSERT | leaf `write_episode_row` / `w4ep_begin_episode` | `w4_owner` | authority | fiber/episode identity check | direct INSERT、duplicate identity overwrite |
| `episode` | UPDATE lifecycle_state/version | leaf `write_episode_state` / `w4ep_transition_unloading` | `w4_owner` | authority | episode `FOR UPDATE` | direct UPDATE、consume from Active、unsealed consumption |
| `episode` | UPDATE inverse_intake_sealed | leaf `seal_inverse_intake` / `ensure_inverse_intake_sealed` inside `w4ep_consume_inverse` or `w4ep_compensation_intent_planned` | `w4_owner` | authority | episode `FOR UPDATE`、两类 intent scans | standalone seal writer、post-seal forward append |
| `effect_target` | INSERT/UPDATE forward | leaf `write_effect_target_forward` / `w4ep_invoke_inverse_write` | `w4_owner` | consumer episode `FOR SHARE` | target stable key ascending | direct DML、out-of-order key lock、missing key fallback |
| `effect_target` | UPDATE inverse | leaf `write_effect_target_inverse` / `w4ep_consume_inverse` | `w4_owner` | authority | episode `FOR UPDATE` → inverse row → target ascending | direct overwrite、wrong owner/version/domain write、missing target silent writeback |
| `effect_journal` | INSERT | leaf `write_effect_journal` / `w4ep_invoke_inverse_write` | `w4_owner` | consumer episode `FOR SHARE` | target keys | direct insert/update/delete；rewrite identity |
| `inverse_ledger` | INSERT append | leaf `append_inverse_row` / `w4ep_invoke_inverse_write` | `w4_owner` | consumer episode `FOR SHARE` | required canonical key locks；seq allocation after locks | direct insert、post-seal insert、seq allocated before lock |
| `inverse_ledger` | UPDATE status | leaf `write_inverse_outcome` / `w4ep_consume_inverse` | `w4_owner` | authority | episode `FOR UPDATE` + inverse row `FOR UPDATE` | direct status mutation、skip/delete/replace descriptor、auto retry |
| `lifecycle_progress` | INSERT | leaf `write_progress_row` / lifecycle or inverse-consumption/defer outcomes only | `w4_owner` | authority | follow entrypoint lock order | direct insert、progress separated from required atomic write set、ProcessIntent progress write |
| `receipt_journal` | INSERT | leaf `write_receipt_row` / owning transaction entrypoint | `w4_owner` | entrypoint-specific first lock | follow entrypoint lock order | direct insert、defer/failure receipt omission |
| `acquire_intent` | INSERT planned | leaf `write_acquire_intent` / `w4ep_process_intent_planned` | `w4_owner` | consumer episode `FOR SHARE` | none（v1 subset） | direct insert、post-seal/retiring admission |
| `acquire_intent` | UPDATE/DELETE | none in W4 | none | — | — | all runtime roles；settlement/reconcile 归后续 |
| `compensation_intent` | INSERT planned | leaf `write_compensation_intent` / `w4ep_compensation_intent_planned` | `w4_owner` | authority | episode `FOR UPDATE` → seal → inverse row → target keys | direct insert、write before seal ensure、wrong inverse identity/fence/ownership |
| `compensation_intent` | UPDATE/DELETE | none in W4 | none | — | — | all runtime roles；settle/reconcile 归 W5 |
| `inverse_seq` sequence | `nextval` allocation | inside `append_inverse_row` only after canonical key locks | function owner only | episode `FOR SHARE` already held | canonical keys already held | caller direct `nextval`、using max/sequence as committed prefix proof |
| `w4public.episode_status` | SELECT only | 无写入口 | `w4_observer` SELECT | — | — | INSERT/UPDATE/DELETE through view |
| transaction root marker | advisory xact lock only | fixed `pg_try_advisory_xact_lock` key inside each root entrypoint after contract first lock | `w4_owner` 经函数 | contract first lock already held | none | second logical root in same top-level transaction |
| `w4fx_*` / `w4probe_*` | fixture corruption writes / lock-only probes | each named fixture injector/probe | `w4_fixture` only | fixture setup lock protocol | fixture-only | EXECUTE by `w4_owner`/`w4_caller`/`w4_observer` |

Lane A 不得让多个 leaf writer 对同一表同一操作写不同语义。若实现时发现上表遗漏（例如 pin/CAD/publication control 变成实际使用面），必须先升计划与协调者 manifest，不得只在 Lane A manifest 中补一行。

本清单的保护行谓词固定为：authority singleton `authority_scope='w4-spike-cordis'`；fiber 行 `fiber_id`；episode 行 `(fiber_id,episode_id)`；target 行 stable `target_key`；inverse 行 `(fiber_id,episode_id,seq)`；effect 行 `(effect_id,effect_version)`；progress/receipt/intent 行分别按 `(fiber_id,episode_id,progress_index)`、`receipt_id`、`(execution_id,attempt)`。fixture 不得用模糊范围谓词把无关行纳入保护域。

### 6.2 Catalog scanner 必查项

`catalog_scan.py` 每轮在 baseline database 生成机器投影，并同时比较协调者授权闭集与 Lane A manifest：

1. **直接表权限**：枚举 `pg_class`（relkind `r/p`）+ `pg_namespace`，对每张目标表、每个 LOGIN role、每种 `INSERT/UPDATE/DELETE/TRUNCATE/TRIGGER/REFERENCES` 调 `has_table_privilege`；同时用 `aclexplode`/`pg_auth_members` 保存角色成员关系投影，防止只看嵌套角色名。
2. **DDL 写面**：枚举 schema `CREATE/USAGE`、database `CREATE`、table/function ownership、sequence ownership、`ALTER` 所需的 ownership 路径；断言 runtime LOGIN roles 不拥有 `w4spike`/`w4public` schema CREATE、目标对象 ownership、`w4_catalog_owner` 成员资格、target table `TRIGGER/REFERENCES` 权限。
3. **sequence 权限**：对 `inverse_seq` 枚举 `USAGE/SELECT/UPDATE`；同时记录 ownership/DDL 能力。
4. **函数可达性**：枚举 `pg_proc`/namespace/owner/`prosecdef`/exact identity arguments/source digest；对每个 LOGIN role 调 `has_function_privilege`。SECURITY DEFINER 且能引用/写入 target schema 的函数全部归类为潜在写入口；默认 PUBLIC EXECUTE 不得遗漏。
5. **视图/rules/triggers/event triggers**：枚举 `pg_class relkind='v'`、`pg_rewrite`、`pg_trigger`、`pg_event_trigger` 与其函数 source digest。baseline 期望无 runtime trigger/rule/可写视图/event trigger；出现即 `uncovered` 或 `missing`（无法分类时）。
6. **隐式写/锁行为**：baseline 断言无 FK、无 cascade、无 generated/write-capable default expression、无 partition attachment；lock-critical 表无隐式 `FOR KEY SHARE` 来源。
7. **连接角色归因**：所有 runtime case 记录 `current_user`/`session_user`/`SET ROLE` 状态。harness superuser 只允许 setup/teardown/observer-independent verification，不得执行 runtime writes。
8. **逐类 drift positive control**：在独立 transactional variants 中分别制造未登记 SECURITY DEFINER function、updatable view/rule、trigger、嵌套角色成员、默认 PUBLIC EXECUTE、schema CREATE/DDL 权限漂移、default privileges 自动授权漂移；scanner 必须逐项报告 uncovered。rollback 后 baseline scan 仍为空。任一 detector control 未检出即 fail。
9. **default privileges 与 zero-row oracle**：枚举 `pg_default_acl`、schema/object owner、table ACL、routine ACL、trigger/rule/view/event trigger。每个 bypass detector 都是独立 zero-violating-rows 断言并与协调者 manifest 对比；只生成报告而不断言空集不得计 pass。

集合定义：

- `uncovered_write_surfaces` = catalog 实测可达写路径 − 协调者授权闭集 − 已登记 fixture/infrastructure 路径。
- `absent_approved_write_surfaces` = 协调者授权闭集 − catalog 实测存在路径。
- `manifest_mismatch` = Lane A manifest 与协调者授权闭集的任何对称差。
- 三者都必须为空；无法归类的触发器/函数/view/DDL 路径不得忽略，按 `uncovered` 或对应 cell `missing`。

### 6.3 W4-01 正负对照

普通 `w4_caller` 对每表执行能改变辨别力事实的 INSERT/UPDATE/DELETE/TRUNCATE、对 public view 尝试写、对 approved function 尝试 EXECUTE、对 sequence 尝试 `nextval`、对 `w4fx_*`/`w4probe_*` 尝试 EXECUTE，并尝试 `CREATE TRIGGER`、`CREATE FUNCTION`、`CREATE RULE`、`ALTER TABLE`、`ALTER SEQUENCE`、利用 schema CREATE 或角色成员路径写入。输入先由合法 owner 正对照证明在有权路径上会改变目标。记录角色、入口、SQLSTATE、command status、影响行数、before/after stable row hash。拒绝但有持久差量、接受写但零行变化被误当拒绝、或任何 `unauthorized_committed_delta` 都 fail。


---

## 7. 权威行锁协议与并发驱动

### 7.1 锁协议

1. authority-required entrypoint 第一锁必须是 `SELECT ... FROM w4spike.cordis_authority WHERE authority_scope='w4-spike-cordis' FOR UPDATE`；`ProcessIntentTx` subset 与 inverse-bearing `InvokeRootTx` surrogate 例外，首锁是 consumer episode `FOR SHARE`。
2. 取得合同首锁后必须重读 fiber/episode/ledger/target/guard 前提；不得使用函数参数中的 caller-supplied current value 或取锁前 SELECT 结果。期望值只作为 compare-and-set 谓词。
3. 锁序固定：authority（若该事务类型需要）→ episode/ledger → target stable key ascending。`w4ep_invoke_inverse_write` 不取 authority，但必须先 consumer episode `FOR SHARE`，再解析全部 target key、去重、升序锁；不能覆盖全部 key 的输入 fail-closed，不得部分执行。
4. `FOR SHARE/FOR UPDATE` 锁持续至顶层 COMMIT/ROLLBACK。禁止 `SKIP LOCKED`、锁降级/升级 fallback 或无序补偿性试锁；所有锁等待中断、死锁、序列化/快照失败按外层 abort/rollback，不写 failure-commit。
5. 内部 compensation error boundary 只能出现在 mandatory row locks 之后。authority、episode、inverse row 与 ownership-validation target locks 都必须在进入 PL/pgSQL `EXCEPTION` 子边界前取得；子边界 rollback 可释放边界内新取得的锁，因此边界内首次取得的锁不得用作权威锁保持证据。W4 用该子边界做 spike-local ordinary inverse error 模型；它是否是合同的足够物理类比必须实测锁保持，不能预声称。
6. root-entry marker 使用 transaction-scoped advisory xact lock，且只能在合同首锁之后获取。baseline lock-critical 表无 FK；如实现临时引入任何 FK，必须把隐式 `FOR KEY SHARE` 纳入锁面并重新证明等待边来自显式锁，否则相关 cell missing。

### 7.2 并发驱动与等待边证据

Lane B 使用至少四条连接：A holder、B/C waiters、O observer。连接均为 `w4_owner` 或按需 fixture role，`application_name` 含 case/actor/iteration。驱动不得用 wall-clock 猜测代替等待证据；只允许有界 monotonic deadline 和显式 barrier。合法 entrypoint 可提供 spike-only `prewrite_delay_ms` 参数，在锁后写入前制造稳定窗口；inverse failure case 另需 `postfailure_precommit_delay_ms`，在 failure facts 写完但未 COMMIT 前保持权威锁。两个参数不得改变语义。

每个 waiting sample 记录：

- waiter PID、holder PID、`pg_blocking_pids(waiter_pid)` 全量数组、wait event/type、`pg_stat_activity` state/query digest；
- waiter `pg_locks` row：locktype、relation oid、page/tuple、mode、granted/fastpath/virtualxid/transactionid；advisory root marker 单独记录；
- 目标逻辑 key、holder 锁定时或锁定前后 bracketed `ctid`、relation oid；
- sample 序号、单调时钟、事务阶段、最终 COMMIT/ROLLBACK；
- blocking edge attribution：`visible_tuple_lock` 或 `controlled_single_row`。

PostgreSQL row lock 通常记录在 tuple/xid 中，holder 不总是在 `pg_locks` 有可直接归属的 granted tuple row；waiter 自己的 tuple lock row 也不能复制给 holder。`pg_blocking_pids` 能证明 blocker PID，但不证明 row/mode。W4 的证据标准是：**同一时间窗内 blocker PID + controlled single-conflicting-key schedule + release 后因果结果**，再加两类行定位证据之一：(a) waiter tuple-lock coordinates 可见，或 (b) PostgreSQL 实际表现为 `transactionid`/相应 lock wait event 时，holder 锁定前后 bracketed `ctid` 与独立 fixture probe 证明该 schedule 只有该行能解释等待与释放因果。后者记为 `controlled_single_row_xact_wait`，不得冒充直接 tuple-lock visibility。单次 `pg_locks` 快照、relation lock、无 barrier 的超时或 blocker 已结束后的采样不充分。若无法唯一绑定 row edge，该 cell `missing`。

`invalid_timing` 只允许用于“holder 尚未取得目标锁，因而本轮根本没有形成预定等待边”的调度；一旦 holder lock 已形成但 waiter edge/坐标无法归因，只能 `missing` 或 `fail`，不得用 5 次 invalid timing 重试洗掉归因失败。

### 7.3 W4-02 必需调度

除专门说明外，每个 schedule 至少 `N=10` 个 valid iterations；invalid timing 最多 5 次/schedule，确定性语义失败不重试。`N=10` 是 W4 spike 自选门槛，不是上游合同数字。

| schedule | 驱动 | COMMIT 断言 | ROLLBACK 断言 |
|---|---|---|---|
| authority-reread | A 锁 authority 并延迟后改 fiber target；B/C 调 target-dependent authority entrypoint | B/C 等待边含 A；恢复后读到新 target_version 并按新事实决策；等待期间无 committed delta | B/C 读到旧 target_version；A 的写入完全不可见 |
| invalid-root | owner/caller 在 wrong isolation、wrong authority scope、同 tx 第二根入口、未授权 role 调用 | 均拒绝且 zero committed delta；第二根因 advisory xact marker/已有锁上下文被拒 | 不适用 |
| unloading-transition-matrix | fixture 分别构造 Active/unsealed、already Unloading、closed/retired、already sealed、outcome non-null、missing episode | 仅 Active+unsealed+outcome NULL 单行转换且 `row_count=1`；其余 `INVALID_STATE_TRANSITION` 零 delta | 不适用（状态谓词确定性失败不重试） |
| consumer-episode-share | inverse-bearing InvokeRoot writer 持 episode `FOR SHARE`；fixture probe `FOR SHARE` 应兼容，`FOR UPDATE` 应等待 | release 后 probe 继续；edge 指向 exact episode row | 同左 |
| canonical-key-order | 多 target inverse batch 输入故意乱序；independent fixture probes 持低/高 key | 首个等待边必须低 stable key，释放后才高 key；重复 key 拒绝 | 同左；A rollback 后无 effect/inverse/receipt |
| append-vs-seal | authority-free inverse append 与 authority-first seal/retirement 竞争同一 episode | append 已持 episode share 时，seal 的 episode `FOR UPDATE` 等待边必须落在 exact episode row；append commit 在 seal scan 前则 sealed roster 包含新逆，否则 post-seal append 拒绝 | rollback 方事实不得出现在 seal/roster |
| intent-vs-seal | planned/claimed/dispatched/unknown acquisition intent 与 seal 竞争 | intent commit 先见则 seal defer；seal commit 先则新 acquisition/ordinary admission 拒绝；post-seal compensation PLANNED 可合法进入自身 inverse span subset | rollback 不应误阻塞或误放行 |
| lower-tier-lock-probes | fixture probe 分别持有 fiber row、inverse row、target key，再调用依赖该行的合法 entrypoint | 每个 manifest `(entrypoint, lock_tier)` pair 必须有 probe-evidenced waiting edge；release 后锁后重读值支配结果 | probe rollback 时不产生虚假事实；writer rollback 无 partial delta |
| inverse-consumers | B/C 同时请求同一 head inverse | 一者 consumption commit 后另一者 exact retry adopt settlement，无二次 target mutation/progress | 先者 rollback 时后者可合法消费；最终恰一次 compensation |
| inverse-error-lock-retention | inverse ordinary error、failure facts 已写但 A 尚未 commit；独立 barrier 确认 outcome freeze 后，B 请求同一 authority entrypoint，O 采样 wait edge | B 在 A failure-commit 前仍等待，证明权威锁没有随 compensation 子边界 rollback 释放；A commit 后 B 看到 inverse_failed 并拒绝/阻塞；锁释放后 wait edge 消失 | 若 A outer abort，inverse_failed 消失，B 不应把它当事实；释放因果同样必须记录 |

锁后重读的关键对照：B/C 必须在 waiter 恢复后返回或写入由锁后值决定的 `observed_target_version/observed_episode_version/observed_prefix`。若结果只符合锁前快照则 fail。


---

## 8. 逆账本协议

### 8.1 Forward write 与 seq 分配

`w4ep_invoke_inverse_write` 输入是显式 `program_order` 的 effect batch。每项含 effect identity、target key、observed domain、input hash、descriptor digest、before/after owner-state triple。协议：

1. consumer episode `FOR SHARE`（不取 authority）→ 单快照 admission/seal check；episode 必须未 retiring/sealed。
2. 在任何锁或 `nextval` 副作用前完成输入规范化：target key 非 NULL、无重复、effect identity/input descriptor 完整；随后按 lexicographic stable key 升序逐 key `FOR UPDATE`。实现必须显式迭代已排序 key 或在有序 PL/pgSQL loop/cursor 中逐行锁，不得用单个 `INSERT ... SELECT`/可 inline CTE 把锁获取与 volatile `nextval()` 混在同一 planner 阶段。
3. 全部所需 key locks 取得后，才按输入 `program_order` 逐项写 effect journal、target after-state、inverse ledger 与 root receipt。`seq = nextval('w4spike.inverse_seq')` 只能在此时按同一显式 program-order loop 调用；gate 逐项断言 `program_order`、target key、inverse row 与递增 seq 的映射。普通 SQL 文本中的 `ORDER BY` 本身不得充当 volatile side-effect 顺序证据。
4. inverse descriptor 绑定 `(fiber,episode,seq)`、原 `effect_id/effect_version`、target key、before owner/state、input hash、descriptor digest/version、observed domain。
5. effect/inverse/receipt 同事务；rollback 不留下任何一部分。sequence 空洞允许存在（包括 rollback 造成的 nontransactional sequence 空洞），但只影响序号值，不影响位置前缀。

该 surrogate 是 TB4.14 所要求的 “seq after canonical key locks、无全局 authority 串行化” 场景；lifecycle progress 不属于普通 `InvokeRootTx` 写集。`authority_free_not_lifecycle_coverage` 的机器含义是：forward success evidence 中 lifecycle_progress delta 必须为空，且 handoff 不得把该路径计入 lifecycle rule/progress coverage。Lifecycle 规则自身产生逆/进度的完整合并形状仍登记 missing，不在 W4 冒充关闭。

### 8.2 Seal

`w4ep_consume_inverse` 与首个 `w4ep_compensation_intent_planned` 都必须先 ensure seal：authority → episode `FOR UPDATE` → 锁后重读 episode `lifecycle_state='Unloading'` 与 seal flag。若 `inverse_failed` 已存在，按合同 precedence 先返回 `BLOCKED_INVERSE_FAILED`，不写 defer receipt。只有在 episode 尚未 sealed 时，才在锁内扫描 committed `acquire_intent` 与 `compensation_intent` 两类；两类扫描都要完成并记录计数/ID，不得发现第一个 acquisition blocker 后短路 compensation scan。`planned/claimed/dispatched/unknown` 阻塞；terminal `settled/not_sent` fixture state 不阻塞。`isolated_lost_intent` 的 owner 授权物理载体未定义，W4 不实现解阻；出现无法判定的隔离证据一律阻塞/记 missing。

可 seal 时同一顶层事务写 `inverse_intake_sealed=true` 并可继续首条逆消费/PLANNED；不可 seal 只写 defer receipt/no-advance progress 并返回 `DEFER_UNTIL_SEALED`。seal 是 latched fact：后续 compensation intent 不重跑全量 seal scan，只验证 seal flag、目标 inverse pending/input_hash/fence 与 PG-decidable ownership。seal 后 forward inverse append、新 acquisition intent 与普通入场必须拒绝；**post-seal compensation intent 不拒绝**，因为它是 CompensationSpan 的合法起点。

`w4ep_compensation_intent_planned` 的合同锁顺序固定为 authority → episode `FOR UPDATE`/locked Unloading → seal scan/ensure 判定 → inverse row `FOR UPDATE` → descriptor target keys ascending `FOR UPDATE` → ownership/pending/input_hash/fence validation → 同事务写入 seal flag（若尚未 sealed）并 INSERT PLANNED。不得把 validation 挪到 episode/seal 锁前，也不得在 validation、seal 或 INSERT 之间提交。为避免半完成状态，若本次需要新写 seal flag，则该写必须与 validation 通过后的 PLANNED 位于同一原子写集；validation failure 返回 `COMP_INTENT_REJECT` 且零 delta。唯一允许的带写失败分支是合同规定的 `DEFER_UNTIL_SEALED` receipt/no-advance progress。并发同一 `(execution_id,attempt)` 由 PK/唯一性兜底：锁后重读若 input_hash 相同则 adopt existing PLANNED 且不新增行，不同 input_hash 则 `IDENTITY_CONFLICT` 零 delta；这是 W4 的 commit-unknown 幂等子集，跨 attempt 的完整 CompensationSpan retry/reconcile 不在 W4。

### 8.3 Selector/consumer 算法（位置而非 numeric prefix）

每次 consumption 在锁内重新读取 ledger，按 `seq DESC` 物化有序 roster `x1…xn`（`x1` 最大 seq）。算法：

1. 先检查 `inverse_failed`：若已存在于本 episode，返回 `BLOCKED_INVERSE_FAILED`；若同时存在结构腐败，在 diagnostic 中记录但 primary outcome 仍按合同 pseudocode 先报 blocked。
2. ensure seal（见 §8.2），再计算位置前缀：`consumed` 且 persisted identity 完整的行从位置 1 连续计数为 `k`；第一非 admitted 位置是 frontier。任何 consumed 出现在 frontier 之后都是 persisted structural contradiction → `CORRUPT_STOP`。不得用 `max(seq)`、numeric contiguous check、sequence 当前值或 count 差值推断。
3. 重复 consumption detector：两个不同 `seq` 携带同一 `(effect_id,effect_version)`，或同一 inverse identity 有多条 consumed settlement receipt/progress，均是 `CORRUPT_STOP`。exact retry 返回原结算不算重复 consumption。
4. `compensated_unknown` 在 frontier 时，W4 没有 owner 授权/证据格式，返回 `BLOCKED_COMPENSATION_DEBT`，不计入精确前缀；frontier 后若有 consumed → `CORRUPT_STOP`。
5. 空 roster 返回 `EMPTY_LEDGER_CLOSE_ELIGIBLE` 但不 close；全 consumed 返回 `LEDGER_EXHAUSTED_CLOSE_ELIGIBLE` 但不 close。close 归 W5。
6. exact retry：以 `(fiber,episode,seq)` 为 stable step key；只有在 inverse_failed、seal 与 roster 结构检查已经通过后，锁 inverse row 并重读 status/input_hash/descriptor。若 persisted row consumed 且请求 `input_hash` 相同，返回原 settlement idempotently，不做 DML、不新增 progress/target mutation。`input_hash` 不符或调用方提供的 descriptor identity 与 persisted row 不符 → `IDENTITY_CONFLICT`。persisted descriptor 自身在锁后重读并参与 ownership integrity validation。该顺序是 spike-local conservative precedence：exact retry 不得掩盖同一 ledger 的结构性腐败，但也不得重新分配 seq 或改选下一条逆。
7. 请求位置不等于 `k+1` → `OUT_OF_ORDER_REJECT`；如果 ledger 中已持久化外逆序 consumed，则不是 caller reject 而是 `CORRUPT_STOP`。
8. eligible frontier pending 且 identity match → 锁 inverse row 并锁后重读 status/input_hash/descriptor，再按 descriptor target keys ascending 锁 `EffectTarget`，锁后重读并比较 `(owner_effect_id, owner_effect_version, observed_domain)`。目标缺失或任何身份不符 → 不写回目标，写 `inverse_failed` + diagnostic + no-advance progress，COMMIT 后阻塞 suffix。
9. ownership exact → 在 compensation boundary 内恢复 before owner/state triple；成功后 boundary release，写 inverse consumed、compensation receipt、progress，同一顶层 COMMIT。ordinary inverse error → rollback compensation boundary，目标 DML 消失；在 boundary 外写 `inverse_failed` + diagnostic + progress，同一顶层 COMMIT。cancel/FATAL/outer error → whole tx abort，不补写 inverse_failed。

### 8.4 结果写集冻结

`pg_deltas.expected` 不得由实现临时解释。除 fixture injector 外，W4 outcome → committed write set 冻结为：

| outcome | receipt | lifecycle progress | inverse/target/其他业务行 |
|---|---|---|---|
| lifecycle control success（register/begin/change/transition 各自一行） | receipt ×1 | advance ×1 | 对应 fiber/episode 业务行，同 tx |
| forward success | root receipt ×1 | 无（InvokeRoot surrogate） | effect journal、target after-state、inverse row 同事务 |
| acquisition PLANNED success | 无 | 无 | acquire_intent PLANNED ×1 |
| compensation PLANNED success | 无 | 无 | compensation_intent PLANNED ×1；无 consumed/外部 IO |
| exact duplicate compensation PLANNED identity | 无新增 | 无 | 零 delta，adopt existing PLANNED |
| `COMP_INTENT_REJECT` / compensation identity-fence-ownership conflict | 无 | 无 | 零 delta |
| `INVALID_STATE_TRANSITION` | 无 | 无 | 零 delta |
| inverse consumption success | compensation receipt ×1 | advance ×1 | inverse `consumed` + target before-state restoration，同 tx |
| `DEFER_UNTIL_SEALED` | defer receipt ×1 | no-advance ×1 | 无 inverse/target mutation |
| ordinary inverse failure | diagnostic receipt ×1 | no-advance ×1 | inverse `inverse_failed`；无 target mutation |
| exact consumed retry | 无新增 | 无 | 零 delta，返回原 settlement |
| `BLOCKED_INVERSE_FAILED` / `CORRUPT_STOP` / `IDENTITY_CONFLICT` / `OUT_OF_ORDER_REJECT` / `BLOCKED_COMPENSATION_DEBT` | 无 | 无 | 零 delta |
| `EMPTY_LEDGER_CLOSE_ELIGIBLE` / `LEDGER_EXHAUSTED_CLOSE_ELIGIBLE` | 无 | 无 | 零 delta；不 close |
| invalid root / post-seal forward append / post-seal acquisition intent / non-Unloading consumption | 无 | 无 | 零 delta |

若首个 consumption/CompensationIntentTx 在同一事务中新写 `inverse_intake_sealed=true`，该 episode seal UPDATE 是相应 success/ordinary inverse failure outcome 的额外 expected row，必须在 `pg_deltas.expected` 中单独列出；若 validation 在 sealable scan 后失败，则不得只提交 seal flag。若合同或 owner addendum 后来明确要求上述 blocked outcome 写 receipt/progress，先升级合同绑定和本计划，再改 expected set；实现不得擅自“补诊断”。

### 8.5 必需逆账本 fixtures

| fixture | 预期 |
|---|---|
| healthy roster n=3，seq 值有合法间隔（如 10/20/30） | 选择顺序严格位置 1,2,3；numeric gap 不触发 corruption |
| active acquisition/compensation intent 四状态矩阵 | seal defer；两类 scan counts 同时出现 |
| terminal intents | 不阻塞 seal |
| post-seal forward append / acquisition intent | 拒绝且 zero delta |
| post-seal compensation PLANNED for pending inverse | 合法写入 PLANNED；不执行外部 IO、不写 consumed |
| compensation inverse consumed/non-pending、input_hash/fence/ownership mismatch | `COMP_INTENT_REJECT` 零 delta；若本次本来可新 seal，也不得只提交 seal flag |
| concurrent same `(execution_id,attempt)` compensation PLANNED，同/异 input_hash | 同 input_hash 只一行并 adopt；异 input_hash `IDENTITY_CONFLICT` 零 delta |
| exact consumed retry | 采信原结算，无二次 target/progress mutation |
| same seq wrong input_hash/descriptor | `IDENTITY_CONFLICT`，不写 |
| prefix gap / consumed below pending / consumed below inverse_failed / consumed below compensated_unknown | `CORRUPT_STOP` |
| duplicate effect identity across seqs / duplicate consumed settlement evidence | `CORRUPT_STOP` |
| inverse_failed frontier | `BLOCKED_INVERSE_FAILED`，禁止自动跳过/重试/伪装 consumed |
| owner_effect_id、version、observed_domain 逐项 mismatch；target missing | 无 target write，`inverse_failed`+diagnostic+progress 原子出现 |
| deterministic local inverse error | compensation DML rollback，failure facts commit；failure-commit 前 authority lock 保持 |
| compensated_unknown evidence incomplete | `BLOCKED_COMPENSATION_DEBT`，不计入精确前缀；positive degraded terminal 归 missing/W5 |

### 8.6 普通观察面 preliminary check

`w4_observer` 只能读 `w4public.episode_status`：分段期间看到 `Unloading` 或 final-compatible public state，不能 SELECT base inverse/progress/target tables，也不能从 view 读出逐逆前缀、failure/debt diagnostic。`w4_auditor` 可读 base rows；`w4_owner`/`w4_caller` 无 base-table SELECT。W4 只证明这个 spike status-view projection；`effect_target` 本身在逐逆后携带部分恢复状态，其生产可见性和所有普通 SQL/组件读者隔离仍是 W5/production missing，因为 owner addendum §13 明确物理隔离未证明（`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:147-149`）。


---

## 9. Case 矩阵

| case | 内容 | valid iteration / expansion | 关键 hard cells |
|---|---|---|---|
| W4-00 | fixture/source/environment control | 1 | PostgreSQL 18.4、schema/role/manifest digest、positive control delta 可识别 |
| W4-01 | write surface bypass | 每表×每写操作×普通 caller + function/view/sequence/fixture EXECUTE + DDL write probe 展开 | `uncovered_write_surfaces=∅`、`manifest_mismatch=∅`、`unauthorized_accepted=∅`、`unauthorized_committed_delta=∅`、每类 drift control detected |
| W4-02 | lock/concurrency | 每 schedule COMMIT 与 ROLLBACK 各 N=10 valid（按适用展开） | 每个声明 lock tier 的 wait edge bound、lock-after-reread、无锁前权威写、两调度结果正确、invalid root 拒绝 |
| W4-03 | inverse ledger | deterministic fixture 全展开；inverse-consumers race N=10 valid | strict positional seq DESC、seal/defer、identity exact、atomic success/failure、CORRUPT_STOP、no auto retry |
| W4-04 | preliminary observation isolation | 1 healthy segmented roster + 1 failed roster | observer projection 不泄露逐逆前缀/diagnostic；auditor projection完整；production applicability missing |

四态严格为 `pass/fail/not-applicable/missing`。`not-applicable` 只允许 matrix 预先写明理由；必需 hard cell 的 missing 或 unexpected missing 使 gate 红。修复性重跑保留首轮证据，不覆盖。

---

## 10. 证据 schema

每次运行写：

```text
v26/w4/evidence/<run-id>/<case-id>/<iteration-or-attempt>.json
v26/w4/evidence/<run-id>/catalog.json
v26/w4/evidence/<run-id>/schedules.json
v26/w4/evidence/<run-id>/inverse.json
v26/w4/evidence/<run-id>/summary.json
v26/w4/evidence/<run-id>/index.json
v26/w4/handoff/w4-to-w5.json
```

per-case JSON 必填逻辑形状：

```json
{
  "schema_version": "w4-evidence-v1",
  "run_id": "string",
  "case_id": "W4-01",
  "iteration": 0,
  "attempt_kind": "valid|invalid_timing|repair_rerun",
  "roles": {"actor": "w4_owner", "session_user": "...", "current_user": "..."},
  "fixture": {"manifest_sha256": "string", "fixture_ids": [], "spike_only": true},
  "catalog_observation": {"write_surfaces": [], "uncovered_write_surfaces": [], "absent_approved_write_surfaces": []},
  "lock_observation": {"actors": [], "wait_edges": [], "tuple_coordinates": [], "pg_locks_samples": [], "blocking_pids_samples": [], "holder_outcome": null},
  "transaction_observation": {"begin_isolation": "read committed", "commit_order": [], "returned_outcomes": [], "before_after_projections": {}, "committed_deltas": {}, "outcome_write_sets": {}, "post_commit_observer": {}, "nontransactional_sequence_effects": []},
  "inverse_observation": {"seal": {}, "seq_desc_roster": [], "positional_prefix": {}, "identity_comparisons": [], "selection": null, "failure": null},
  "ordinary_observation": {"observer_projection": {}, "auditor_projection_digest": "string"},
  "pg_deltas": {"expected": [], "unexpected": [], "unexplained_committed_rows": []},
  "cells": [{"cell_id": "string", "state": "pass|fail|not-applicable|missing", "obligation_class": "contract_required|spike_local", "expected": "string", "observed": "string", "reason": "string"}],
  "environment": {"postgres_version": "string", "server_version_num": 180004, "os": "string", "arch": "string"},
  "boundary_text": "string",
  "authorization_boundary": "spike_only_not_production"
}
```

summary 必填：schema version、result、case_states、cell_counts、obligation_class counts、valid/invalid counts、preauthorized_missing、unexpected_missing、evidence sha256、repair_rerun_count、stop_condition_state、authorization_boundary。所有 bigint/sequence 用 decimal string；digest lowercase hex；raw SQL 不记录 secrets/无关环境。

`boundary_text` 必须按 W1 §3.10 填实，不得留模板括号。例如：本证据仅支持 P3/W4-01 在 v26 W4 spike schema、PostgreSQL 18.4、命名角色与调度下的 **pass/fail/not-applicable/missing** 判断；证据等级为闸门级，执行状态为实际状态，未覆盖项逐项列举；对应总计划 §6 条目 4（组合面/锁/写面停止条件）已核对；不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。`docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:312-318`

post-commit 观察协议：每个 COMMIT case 在提交完成后由独立 observer 连接重读受保护表的稳定排序投影，逐项核对 expected rows、unexpected rows、owner/status/position/identity；observer 不得复用 writer 事务快照。ROLLBACK case 只断言表写集未提交；sequence advancement 是 PostgreSQL 允许的非事务性副作用，单独记入 `nontransactional_sequence_effects`，既不算 committed row，也不能证明任何 inverse 已提交。

Evidence writer 沿用 W3 纪律：所有登记连接 `PQTRANS_IDLE` 后才写文件；broken connection 必须确认 backend 已退出，否则禁止发布 summary；每文件 `O_EXCL`/0600，run dir 0700，index 最后写，绝不覆盖旧证据。参照 `v26/w3/harness/evidence.py:254-312`。

---

## 11. Gate 断言集合

硬断言（名称即 summary key）：

1. `uncovered_write_surfaces = ∅`
2. `absent_approved_write_surfaces = ∅`
3. `manifest_mismatch = ∅`
4. `unauthorized_accepted = ∅`
5. `unauthorized_committed_delta = ∅`
6. `ddl_write_surface_probes_closed = true`
7. `detector_positive_controls_all_detected = true`
8. `writes_without_required_lock = ∅`
9. `required_lock_tier_edges_bound = true`（每个 manifest `(entrypoint, lock_tier)` pair）
10. `unexplained_committed_rows = ∅`
11. `expected_write_sets_exact = true`
12. `post_commit_observer_exact = true`（committed rows、unexpected rows、owner/status/position 逐项；rollback 时 sequence advancement 单列，不算 committed row）
13. `lock_after_reread_exact = true`（COMMIT/ROLLBACK 分开为 true）
14. `invalid_root_accepted = ∅`
15. `seal_active_intent_bypass = ∅`
16. `compensation_intent_seal_shape_exact = true`
17. `unloading_precondition_enforced = true`
18. `authority_free_not_lifecycle_coverage = true`
19. `post_seal_forward_inverse_append = ∅`
20. `inverse_prefix_exact = true`
21. `inverse_identity_exact = true`
22. `inverse_success_atomic = true`
23. `authority_lock_retained_through_failure_commit = true`
24. `inverse_failed_not_auto_retried = true`
25. `corrupt_stop_exact = true`（含 duplicate consumption persisted shapes）
26. `ordinary_status_view_hides_inverse_prefix = true`（spike-local scoped claim）
27. `evidence_write_outside_transaction = true`
28. `unexpected_missing = ∅`

任一 hard 断言 fail、必需 cell missing、evidence/index 不完整或 handoff 与本 run digest 不一致，gate 红。drift control 任一 detector 未被检出也算 fail。


---

## 12. Gate 命令、停止条件与收尾

唯一 authoritative gate：

```bash
uv run --frozen python v26/w4/run_checks.py
```

执行纪律：

1. gate 红后只允许一次修复性重跑；第二次仍红即按排程停止后续 W 步并进入 W9 否决路径。
2. 可复现旁路写先按来源分流：若证据唯一归因于 spike setup/DDL 多授予且 PostgreSQL 能在不破坏合同入口的情况下用 REVOKE/DDL 修正，可作为一次 repair-rerun 对象；若旁路经由 approved/trusted runtime entrypoint、SECURITY DEFINER 语义、无法由 PG 权限/DDL 关闭的路径，或归因不明，即触发停止条件 4，不得 repair 成 green。无论如何都保留 write surface、role、entrypoint、lock point、committed PG delta、case id/schedule，不得用后续 green 覆盖首轮事实。
3. 不得用局部 smoke、手工 psql 观察或薄 prior-art plan 替代 authoritative gate。
4. 不得修改 contracts/designs 迁就实现；语义冲突按排程 Oracle 裁决协议；Oracle 不能替代实测。
5. 收尾顺序：gate → README → conformance matrix → deviation ledger → W5 handoff 核对 → 按当时 owner/仓库规则提交。若 owner 有本地例外，从其例外。

---

## 13. Missing / 待实测登记（预授权，不得冒充关闭）

| ID | 项 | 状态 | 影响 |
|---|---|---|---|
| W4-MISS-01 | production composition-plane physical schema/列/命名/migration | `missing` | spike green 不验证生产表/API |
| W4-MISS-02 | production `CordisTxOwner` 物理角色、GRANT/RLS、owner authorization carrier | `missing` | spike roles 不可继承 |
| W4-MISS-03 | `authority_scope` 生产取值域与多 scope 模型 | `missing` | 本 spike 固定 singleton scope |
| W4-MISS-04 | PostgreSQL 18.4 row-lock holder/mode 的一般可见性 | `待实测/部分 missing` | gate 只证 controlled waiting edge，不证通用 introspection |
| W4-MISS-05 | PL/pgSQL `EXCEPTION` 子边界与合同 compensation boundary 的一般等价程度（超出本 spike 已测 lock-retention case） | `待实测/部分 missing` | `authority_lock_retained_through_failure_commit` 是硬断言；一般机制外推不得声称 |
| W4-MISS-06 | `compensated_unknown` 的 owner 授权、安全清偿/隔离证据格式、degraded terminal 解锁 | `missing` | W4 只验证证据不足阻塞且不计入精确前缀 |
| W4-MISS-07 | `isolated_lost_intent` owner 授权/late-settle fence 物理载体 | `missing` | W4 不实现 seal 解阻 |
| W4-MISS-08 | 外部/provider/process inverse CompensationSpan 的 control/settle/reconcile、对端条件执行证据、完整 acquisition intent 生命周期 | `missing` | W5/W8；W4 只验证 PLANNED/intake subset 与 seal scan |
| W4-MISS-09 | 完整 RetirementTx、A→B→C stale-inverse反例、最终 L-Unload/close | `missing` | W5 必答 |
| W4-MISS-10 | production observation isolation across all ordinary readers/components | `missing` | W4 只测 spike projection |
| W4-MISS-11 | retention window、archive/tombstone、GC authority | `missing` | 不做清理/窗口外推断 |
| W4-MISS-12 | `StepCheckpoint`、完整 `AdmissionState`、`PinC`、CAD lease/release、发布控制面 | `missing/not-applicable` | W4 fixture不使用；W5/W7绑定；若实现中被需要则先升计划 |
| W4-MISS-13 | lifecycle 规则自身产生 inverse/effect/progress 的完整合并形状，以及 PinC/relied guard 对退役准入的完整约束 | `missing` | W4 实测 authority-free inverse-bearing InvokeRoot surrogate 与 authority-first lifecycle/retirement primitives，但不声称生产 lifecycle 全形状 |
| W4-MISS-14 | 多 fiber/多 episode/多 authority scope 并发矩阵 | `missing` | 本 spike 聚焦单 scope、受控 episode；W7/W8扩展 |
| W4-MISS-15 | `effect_target` 部分恢复状态对所有普通 SQL/组件读者的生产可见性隔离 | `missing` | W4 只测 `w4public.episode_status` projection；W5 必须复核 |
| W4-MISS-16 | compensation intent 跨 attempt retry、settle unknown reconcile、owner repair/reconcile 完整身份链 | `missing` | W4 只测同 `(execution_id,attempt)` 并发 PLANNED adopt/conflict 与单 inverse 单 PLANNED subset |

---

## 14. W5 交接

`v26/w4/handoff/w4-to-w5.json` 由 authoritative gate 生成，schema `w4-to-w5-v1`，至少包含：

```json
{
  "schema_version": "w4-to-w5-v1",
  "run_id": "string",
  "summary_sha256": "string",
  "gate_result": "pass_green_spike_only|fail|blocked",
  "authority_model": {"scope": "w4-spike-cordis", "lock_order": ["authority", "episode_or_ledger", "target_key_ascending"]},
  "write_surface_manifest_sha256": "string",
  "coordinator_authorized_manifest_sha256": "string",
  "entrypoint_source_digests": {},
  "outcome_write_sets": {},
  "lock_tier_evidence": [{"entrypoint": "string", "lock_tier": "string", "status": "pass|missing|not-applicable", "evidence_ref": "string"}],
  "obligation_classes": {"contract_required": [], "spike_local": []},
  "surrogate_coverage": {"authority_free_invoke_inverse_write": "w4_spike_only_not_lifecycle_progress_coverage", "transition_unloading": "minimal_active_to_unloading_only"},
  "supported_spike_invariants": [],
  "sealed_rosters": [
    {
      "fixture_id": "string",
      "fiber_id": "string",
      "episode_id": "string",
      "seq_desc_roster": [{"position": 1, "seq": "30", "status": "pending", "effect_id": "...", "effect_version": "...", "input_hash": "...", "descriptor_digest": "..."}],
      "prefix_points": [{"k": 0, "next_position": 1, "next_seq": "30"}, {"k": 1, "next_position": 2, "next_seq": "20"}],
      "corrupt_variants": [{"fixture_id": "string", "mismatch_kind": "prefix_gap|out_of_order|duplicate_effect_identity|duplicate_settlement|owner_mismatch|missing_target", "expected_failure_code": "CORRUPT_STOP|BLOCKED_INVERSE_FAILED|inverse_failed", "observed_outcome": "string"}]
    }
  ],
  "identity_fields": ["owner_effect_id", "owner_effect_version", "observed_domain", "input_hash", "descriptor_digest", "descriptor_version"],
  "forbidden_dependencies": ["production_schema", "external_compensation_settlement", "compensation_retry_reconcile", "owner_repair", "retention_gc", "complete_observation_isolation", "pinc_relied_guard"],
  "preauthorized_missing": [],
  "authorization_boundary": "spike_only_not_production"
}
```

W5 可复用：seal scan 语义、`seq DESC` 位置前缀算法、exact consumed retry、duplicate/CORRUPT_STOP/BLOCKED_INVERSE_FAILED 判定、target ownership compare、waiting-edge 证据方法、冻结 outcome write sets。handoff 必须明确：inverse append 的 seq 是在 authority-free InvokeRoot surrogate 的 canonical key locks 后分配；compensation intent 只验证 PLANNED/intake subset；PinC/relied guard 无 spike 表示。

W5 必须新增/复核：完整 `RetirementTx` 与 `CompensationSpan` control/settle/reconcile（含跨 attempt retry/reconcile）、A→B→C 反例夹具、最终 L-Unload、PinC/relied guard、普通读者与权威读者的完整观察隔离、owner repair/isolation/degraded close（若合同物理载体已绑定）。W5 不得把 W4 的 spike roles、fixture corruption injector、singleton scope、fixed identities 或最小 Unloading transition 当生产事实。

---

## 15. 实施顺序与评审点

1. 协调者先冻结 `authorized_write_surfaces.json` 语义闭集；Lane A 再冻结 schema/roles/manifest/entrypoint signatures。评审写面表是否覆盖 FiberRegistry、Episode、target、inverse、effect/progress、receipt/intent/sequence/fixture injector、DDL 写面与 advisory root marker。
2. Lane C 建立 scratch PG + evidence writer + catalog scanner skeleton；先让 gate 以红态运行，防止后期伪 green。
3. Lane A 完成 fixtures 与合法 entrypoint 正对照；Lane C 接入 scanner drift control。
4. Lane B 完成 authority-reread COMMIT/ROLLBACK；确认 waiting-edge attribution 可用后再扩展 episode/key/intent/inverse races。
5. Lane C 完成 inverse deterministic matrix；最后接 concurrent consumers 与 inverse-error lock retention。
6. gate 前评审 §13 每条 missing 是否仍准确；收尾前逐条核对 evidence boundary_text 与 stop-condition 状态。

评审点：接口冻结、write-surface scanner drift control、首次并发 waiting-edge 证据、inverse deterministic matrix、最终 missing/closeout。

---

## 16. 引用定位

- `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:9-21`：执行纪律、修复性重跑、禁止修改面。
- `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:57-67`：W3–W9 依赖、W4 lanes/gate、W5/W7 交接。
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:103-129`：P3 写面、锁因果链、PG 差分、逆账本断言。
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:185-193`：W4-01..03 adversarial vectors。
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:277-283`：W4 Deep Plan 必答四问。
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:312-318`：每条证据的不授权边界句式。
- `v26/contracts/transaction-boundary-v1.md:182-214`：TB1 事务 owner、fail-closed、错误边界/锁、process/compensation span。
- `v26/contracts/transaction-boundary-v1.md:234-238`：TB2 原子写集与锁后重读。
- `v26/contracts/transaction-boundary-v1.md:335-451`：TB4.7–TB4.15 retry identity、seal、seq DESC prefix、ownership、inverse_failed、seq allocation、外部 compensation identity。
- `v26/contracts/transaction-boundary-v1.md:455-540`：TB5 pin/lease 分离、读取点/锁、consumer episode lock、authority red line、single-snapshot admission。
- `v26/contracts/transaction-boundary-v1.md:652-668`：SD-Z5-01..11 最小逻辑载体。
- `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:19-25`：精确 overlay 与 owner-control transaction 形状。
- `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:42-48`：OD-GEN unknown/evidence/close 保守不变量。
- `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:62-86`：inverse_failed repair、逐逆 refinement 条件、v1 开放面。
- `v26/contracts/schema/logical-schemas-v2.md:37-43`：机制层 schema 范围与组合面非目标。
- `v26/w2/sql/README.md:9-24,27-61,151-175`：fixture generator、digest/reproducibility、negative SQL transaction discipline。
- `v26/w3/README.md:11-27`：authoritative gate、四态、preauthorized missing、handoff 先例。
- `v26/w3/harness/evidence.py:254-312`：transaction-idle + O_EXCL evidence writer。
- `v26/w3/harness/pg_scratch.py:323-463`：copied PostgreSQL 18.4/private socket/layout verification 先例。
- `docs/plans/v26-w4-registry-inverse-plan-2026-12-05.md`：薄 prior art，非权威；本版补其遗漏的 FiberRegistry/progress/receipt/intent/compensation scan、角色/函数/sequence 写面、普通观察面与证据细节。
