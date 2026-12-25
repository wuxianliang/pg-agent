# V29 G2 Successor Ready Contract v1

**状态：R0 合同已固定；生产实现与 live 验收尚未开始。**

本文是 `G2-PARK-SUCCESSOR-READY` 的唯一实施合同，绑定 worktree HEAD `7be919d9183cae066bb1eb67a0158b01eebf6c3a`。相对生产基线 `2a794e1`，该 HEAD 只新增 `docs/plans/v29-g2-m8-successor-ready-deep-plan-2026-12-25.md`。本文不修改 frozen step 9、既有 profile、历史 handoff、M9 source pin 或任何 deferred park，也不宣称 G2 integrated closed。

规范依据是上述计划 §1–§6 和本文末尾列出的实际 SQL/Python 源。历史 M8 只证明：旧链首格 `ready.delivery.open` 错发 ready，进入 1 格、完整通过 0 格、其余 38 格未运行；它不是新链的通过证据。

## 1. 目标、不变量与边界

1. 同一 run 只有在终态、前五阶段和原有安全条件全部满足，且七类债务均不存在 `open/reconciling/accepted_unknown` 时，才可首次发布第六阶段 `ready_for_successor`。
2. 第七类 `delivery` 必须同时进入拒绝判定和 ready stage input；只修最终 `debt_ids` 不构成修复。
3. ready 的 `debt_ids` 是发布时同 run **全部**债务的不可变快照，含 `resolved`，不含其他 run；阻塞数组只是其中仍处于三种阻塞状态的子集。
4. 已提交的阻塞债务必须使第六阶段返回稳定拒绝，保持恰五条阶段见证且零第六阶段写入。ready 提交后到达的新 execution dispute 必须稳定返回 `ready_published`，不得插入债务或改写见证。
5. 单一业务 reducer 仍是 `advance(uuid,bytea)`。新增入口只是版本化、operator-only 的 execution-dispute authority，不是第二业务 reducer、通用 DML、delivery writer 或 successor-creation writer。
6. 本项只消费 delivery 等七类债务，不兑现其生产者；不把 ready 等同 delivery completion、后继创建、外部发送或外部观测可信化。

## 2. Migration 13、`g4r` 与受检对象

### 2.1 注册与 profile

新增唯一 migration：

| 字段 | 固定值 |
|---|---|
| version | `13` |
| step_name | `0013_runtime_successor_ready` |
| domain / artifact | `runtime` / `registrar_file` |
| schema filename | `v29/runtime/schema_v2_ready.sql` |
| depends_on | `(9,11,12)`，两处 registrar metadata 完全一致 |
| 三个策略位 | `True,False,False`，与 step 9 相同 |
| 分隔符 | 文件内恰一个既有 begin/end step；digest 输入是 `_extract_delimited_sections` 返回的 step buffer |

`v29/runtime/migrations.py` 只追加不可变 `MigrationStep`；`v29/migrations.py` 追加相同 catalog metadata。依赖 9 提供被替换对象，11 经 10 保留 new-attempt 策略，12 保留 settlement projection；后两者是完整产品基线约束，不表示 barrier 调用 projection。版本 6 继续是 deferred hole。

```text
G4R_REQUIRED_VERSIONS = tuple(sorted(set(G4V2_REQUIRED_VERSIONS) | {13}))
                     = (1,2,3,4,5,7,8,9,10,11,12,13)
```

同步 `REGISTRY_PROFILE_REQUIRED_VERSIONS`、`REGISTRY_PROFILE_ALLOWED_VERSIONS`、`_check_profile_registration` 和 `_load_step_registry`。g4r 的 profile 自检明确拒绝 6，并要求 registrar 集合含 `{7,8,9,10,11,12,13}`。`g4r` 只是 registry profile，不增加 `accept --profile g4r`，也不成为第九个 base gate。正常 g4v2→g4r 只应用 `[13]`；fresh g4r 应用上述 12 步；再次应用返回 `[]`。

旧 g1/g2/g3/g4/g3v2/g4v2 的集合和 step 9 字节/pin 不变。合法 13 在旧 profile 中被过滤；含 13 的 ledger 由旧链读取为 `missing_registrar`，不是 `unknown_higher_version`。`current` 通过真实 registrar 自然发现 13，normalize 仍先于 profile 过滤，稀疏测试注册仍被允许。

live unknown 负探针改为 `14,'0014_unknown'`；对应 current/g1 假 registrar、ledger、名称和错误文本同步。14 不进入任何 profile，声明未知版本仍报 `unknown version 14`，ledger 仍报 `unknown_higher_version`。不得全局替换数字 13。

### 2.2 DDL 与 manifest

旧 `v29/runtime/guarded_ddl_manifest.json` 和其 step-9 SHA-256 `f6f2d0c14704d5e6754ca41039437a18a4c16567ffdca06545a6320d971a79ac` 只读。新增 `v29/runtime/guarded_ready_manifest.json`，顶层闭字段恰为：

```text
schema, version, step_name, depends_on, step_sha256, owner,
functions, replacements, acl, object_delta
```

固定 `schema=v29-g4r-guarded-ready-manifest-v1`、`version=13`、`step_name=0013_runtime_successor_ready`、`depends_on=[9,11,12]`、`owner=v29_cordis_executor`。`functions` 恰三项，`replacements` 恰下列两个既有签名，`object_delta` 明确零新增表、列、触发器和旧 stub 替换。`acl` 只表达下表所列 owner、PUBLIC revoke 和精确 EXECUTE grant。

| 对象 | 创建形式与属性 | 有效 EXECUTE ACL |
|---|---|---|
| `v29_cordis.g4_barrier_blocking_debts(uuid) returns jsonb` | `CREATE OR REPLACE`；SQL `STABLE`；`search_path=pg_catalog,v29_cordis,pg_temp` | owner 固有；REVOKE PUBLIC；不向任何业务角色 grant |
| `v29_cordis.barrier_stage(uuid,text) returns bytea` | `CREATE OR REPLACE`；PL/pgSQL `VOLATILE SECURITY DEFINER`；保留 `search_path=v29_cordis,pg_catalog` 和参数名 | owner 固有；REVOKE PUBLIC；仅 `GRANT v29_runtime` |
| `v29_cordis.g4_report_execution_debt(uuid,uuid,text,text) returns bytea` | `CREATE FUNCTION`；PL/pgSQL `VOLATILE SECURITY DEFINER`；`search_path=pg_catalog,v29_cordis,pg_temp` | owner 固有；REVOKE PUBLIC；仅 `GRANT v29_operator` |

三函数均显式 `ALTER OWNER TO v29_cordis_executor`。runtime、loader、readonly、PUBLIC 均无 writer EXECUTE；operator/runtime 不获得任何新表 DML，既有 runtime/readonly SELECT 不扩权。禁止角色继承扩张、通用 grant、动态 SQL、额外表权限和 manifest 外 owner/ACL 语句。

专属 loader 用 duplicate-key-rejecting JSON 解析，拒绝未知/缺失字段、错版、错签名/数量、重复函数、非预期语句和额外授权。固定 pin、manifest、`step.digest` 与实际 buffer 必须同时等于 `_sha256_text(step.buffer)`；R1 在最终字节审查后固化该值，执行器不得从现树自动采信。`_apply_one_step` 对 13 无条件调用 `_validate_g4r_guarded_step`，即使函数被删空也不能落入豁免，也不借用 step 12 的 effects/runs 规则。

step 内除三函数及其固定 owner/ACL 外，只允许一个受整步 digest 约束的静态升级校验 `DO` 和固定顺序：

```sql
LOCK TABLE v29_cordis.runs, v29_cordis.debts, v29_cordis.successor_readiness IN EXCLUSIVE MODE;
```

对 step 9 的两函数做静态对照：helper 只允许新增 `delivery`；barrier 只允许本文 §3 的隔离检查、全债锁定和锁后重读差异。其他 ABI、阶段、digest 和 replay 字节形状不变。保持既有默认 function-body checking；负例固定覆盖错 domain/filename/name/deps、重复 13、缺 9/11/12、插入 6、错 digest、额外函数/授权，以及合法 13 在旧 profile 被过滤但在 g4r 必须存在。

unmarked 13 的 `_object_names` 探测只排除已由 step 9 拥有的两个替换签名，仍探测新 writer；不得把二者加入全局 `_declared_stub_names()`。marked 13 必须复核三签名、规范化定义、owner、security/volatility/search_path 和有效 ACL，而非 loose name。应用前拒绝未标记的先行替换并核验 step-9 前身/ACL；应用后和 no-op 重读做同类 catalog 校验，保留 `object_without_marker`、`object_missing`、`missing_dependency` 等分类。

## 3. Successor readiness 生产合同

### 3.1 七类债务与六阶段

阻塞谓词唯一为：

```text
run_id = 目标 run
kind ∈ {delivery,dispatch,inverse,compensation,execution,cleanup,settlement}
state ∈ {open,reconciling,accepted_unknown}
```

`g4_barrier_blocking_debts` 保持 SQL STABLE，返回按 `debt_id::text` 升序的 JSON array，空集为 `[]`。`resolved` 不阻塞但留在全债快照。前五阶段的 `stage_input.blocking_debt_ids=[]`，不提前拒绝，也不为前五阶段新增债务锁。

六阶段和序号固定为 `drain=1 → recheck=2 → assemble=3 → publish=4 → teardown=5 → ready_for_successor=6`。每阶段独立事务。持久 effect 恰一条 `kind=barrier,status=succeeded`，其 run/fiber/episode 分别等于 run ID、run owner fiber/episode；`effect.input` 等于首次响应的 `stage_input`。`successor_readiness` 主键仍是 `(run_id,stage)`，另受 `(run_id,stage_seq)` 唯一约束。

首次成功响应字段恰为：

```text
{v,ok,disposition,run_id,stage,stage_seq,effect_id,stage_input,
 stage_input_digest,stage_receipt_digest,terminal_digest,barrier_digest,
 ordered_stage_receipts,debt_ids,ready}
```

其中 `v=1,ok=true,disposition=committed`。已发布阶段的 replay 字段恰为上述集合删除 `stage_input`，并仅把 `disposition` 改为 `replay`；replay canonical bytes 不等于 committed bytes 是既有且保留的 ABI。oracle 从持久 `effect.input` 重算输入摘要，不向原响应伪补字段，也不要求 replay 携带 `stage_input`。

第六阶段阻塞拒绝的 canonical object 恰为：

```text
{v:1, ok:false, disposition:stale, stage:ready_for_successor,
 error:{code:blocked_unknown, retryable:true, detail:{debt_ids:[...]}}}
```

`debt_ids` 精确等于文本排序的同 run 阻塞子集。拒绝不创建第六 effect/readiness、不分配事件或 ID；未发布第六阶段不是 replay，**在阻塞集合尚未改变期间**重复调用仍返回相同拒绝且全表零写。真实 resolution 提交后不再要求旧拒绝复现，后续首次发布按新事实独立判定。

### 3.2 独立 digest 公式

定义 `H(domain,x)=SHA256(UTF8(domain) || NUL || canonical_json_bytes(x))` 的小写 hex。下列期望由独立 run/effect 事实重建，不能调用被测 SQL helper 生成期望值：

| 值 | 公式 |
|---|---|
| terminal snapshot | `S={status,scope_id,driving_generation,waiting_interaction_id}`；`terminal_digest=H(v29.snapshot.v1,S)` |
| terminal result digest | result 非空时 `SHA256(canonical_json_bytes(result))`，否则 null |
| stage input | `I={run_id,stage,terminal_status,terminal_result_digest,terminal_digest,blocking_debt_ids}`；`input_digest=H(v29.barrier-input.v1,I)` |
| barrier effect ID | `md5('v29.barrier.effect.v1/' \|\| run_id \|\| '/' \|\| stage \|\| '/' \|\| input_digest)::uuid` |
| stage receipt | `H(v29.barrier-stage.v1,{run_id,stage,stage_input_digest,effect_id})` |
| final barrier | `H(v29.barrier.v1,{run_id,terminal_digest,ordered_stage_receipts,debt_ids,ready:true})` |

每个 receipt 恰为 `{stage,seq,effect_id,digest}`。第 k 阶段的 `ordered_stage_receipts` 是 seq `1…k`；前五条 `ready=false,barrier_digest=null,debt_ids=[]`。仅 publish 可首填 `runs.terminal_digest` 并新增恰一条关联 run 的 `receipt` event，同时 allocator 前进 1；相同 digest replay 不重写。ready 行具有六张 receipt、非空 terminal/barrier digest、`ready=true` 和完整有序 `debt_ids`。

### 3.3 ready 锁序与隔离级别

首次发布第六阶段时，在既有 run `FOR UPDATE`、published replay 检查和全部前置条件之后：

1. 用一条独立、非 aggregate 的 `SELECT … FOR UPDATE`，按 `debt_id::text` 升序锁住同 run **所有**债务行；不得使用 `SKIP LOCKED`、`NOWAIT` 或锁前缓存。
2. 下一条 SQL 重新调用 blocking helper。
3. 按该结果拒绝，或同事务重取 stage input 和全部 ID，原子写 effect+readiness；锁持有到事务结束。

helper 本身不锁行。resolver 保持 frozen step 7 的 `debt → resolution/update`，不得反向增加 run 锁。锁图为：

```text
dispute writer: run → 检查/插入
ready:          run → debt[文本升序] → 锁后重读 → 发布或拒绝
resolver:       debt → resolution/update（不回取 run）
```

run 锁封闭“查询时为空、随后插入”的幻影窗口；debt 锁封闭 resolver 不锁 run 的更新窗口，二者不可互代。每事务只执行一项竞争操作，不串接逆序写。

新 writer 和第六阶段首次发布只接受 `READ COMMITTED`。writer 在取 run 锁前检查隔离级别；第六阶段在 published replay 之后、首次发布前检查。`REPEATABLE READ` 和 `SERIALIZABLE` 均以 SQLSTATE `25000` 抛错且零写。已发布第六阶段的纯 replay 不重算、不因强快照隔离改写见证；其他五阶段保持既有隔离/replay 行为。writer 没有 replay 例外，即使同参 dispute 已 resolved/ready，在强隔离下仍于任何 run 锁或业务返回之前得到 SQLSTATE `25000`。

## 4. 最小 execution-dispute authority

### 4.1 入口、参数与真实主体

```text
v29_cordis.g4_report_execution_debt(
  p_run uuid, p_effect uuid, p_outcome_digest text, p_evidence_ref text
) → bytea
```

生产调用是直接 SQL 函数调用，无测试开关、bootstrap、fixture 或第二 reducer。数据库 ACL 拒绝无 EXECUTE 者必须为 SQLSTATE `42501`，不得转成业务 pass。函数内首先以 `pg_has_role(session_user,'v29_operator','USAGE')` 防御性检查组身份，再以 `principal_id(session_user)::text` 派生债务主体；不得信任调用者声明的 principal。测试 LOGIN 使用既有 `v29c_[0-9a-f]{20}`、`LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS` 形状，恰一个直接 group membership。

参数拒绝 NULL；`p_outcome_digest` 必须匹配 `^[0-9a-f]{64}$`；`p_evidence_ref` 字符长度须为 1…128、含至少一个非 whitespace 字符，原样保存、不 trim。evidence_ref 只是审计引用，不是已认证外部观测。入口不接收事实 JSON、kind、state、principal 或任意 debt ID。

### 4.2 锁后重读与求值优先级

函数求值优先级固定为：**数据库 EXECUTE ACL → `session_user` operator 组检查与 principal 派生 → 事务隔离检查 → 参数形状检查 → run 锁和锁后事实绑定 → 既有 dispute replay/conflict → late-ready 拒绝 → insert**。除 ACL 外，以下步骤均在函数内执行；在 READ COMMITTED 和参数检查通过后，每一步均使用等待 run 锁后的新语句快照：

1. `SELECT … FOR UPDATE` 锁目标 run；不存在返回 `not_found_or_denied`。
2. 重读 run：`ended_at IS NOT NULL`、`status='terminal_success'`、`terminal_digest IS NOT NULL`。
3. 重读指定 effect，必须满足 `effect.run_id=p_run`、`effect.fiber_id=run.owner_fiber_id`、`effect.episode_id=run.owner_episode_id`、`kind='tool_call'`、`status='succeeded'`。缺行、跨 run 或 owner 绑定不符按 `not_found_or_denied`；kind/status 不符按 `invalid_state`。
4. 同 run 不得有 `kind<>'barrier' AND status IN ('ready','claimed')` 的 effect，不得有 `consumer_run_id=p_run AND released_at IS NULL` 的 pin。
5. 独立重算 `SHA256(canonical_json_bytes(effect.outcome))`，要求实参、存储 `effect.outcome_digest` 和重算值三者相等。成功 tool effect 的实际持久 outcome 是 `advance` 成功结算写入的对象，oracle 从库中 outcome 独立计算，不复用 fake 回调对象。
6. 计算 dispute ID `d=md5('v29.debt.execution_dispute.v1/' || p_effect::text)::uuid`，与 unknown debt 域分离。按 d 读取既有行并比对完整不可变绑定：`kind='execution'`、`reason_code='execution_dispute_v1'`、派生 principal、run/effect/fiber/episode/evidence_ref，以及 effect 当前不可变 outcome digest。
7. 完全相同的既有行返回 `replay`，即使该债务已 resolved 或 ready 已发布，也不重开；异参或 ID 碰撞返回 `request_conflict`。这两项先于下述 late-ready 检查，且不得 `ON CONFLICT DO NOTHING` 后盲报成功。
8. 无同事实行时，另句检查同 run 是否已有第六阶段行；有则返回 `ready_published`，不插入债务。否则只插入一条新 dispute 并返回 `committed`。

run 锁使两个 writer 串行；debt 比较不要求 mutable state 相同，replay 响应也不暴露 state。resolver 可独立把 dispute 转为 resolved/accepted_unknown，但不会改变上述不可变绑定。

### 4.3 精确返回和拒绝表

所有业务返回由 `v29_cordis.respond` 编码为 canonical JSON bytea。成功 object 恰为：

```text
{v:1,ok:true,disposition:committed|replay,run_id,effect_id,debt_id}
```

成功不带 `state`、`schema`、`result` 或 `error`。三个 ID 均为小写 canonical UUID 文本。错误 object 恰为 `{v:1,ok:false,disposition,error}`，不带 run/effect/debt ID；`error` 沿用 `g4_session_error` 的 `{code,retryable[,detail]}`，不得混入 `error_v1` 形状。下表“无”表示 **detail 键不存在**，不是 `detail:null` 或 `detail:{}`。

| 条件 | disposition / error | detail |
|---|---|---|
| 坏参数形状 | `invalid` / `invalid_args`, retryable=false | 无 |
| 防御性 operator 组检查失败 | `invalid` / `permission_denied`, false | 无 |
| run/effect 缺失、跨 run、owner 绑定不符 | `invalid` / `not_found_or_denied`, false | 无 |
| run 非 terminal_success 或 ended_at 为空 | `stale` / `invalid_state`, true | `{reason:run_not_terminal_success}` |
| run.terminal_digest 尚未 publish | `stale` / `invalid_state`, true | `{reason:terminal_digest_missing}` |
| effect 非 tool_call 或非 succeeded | `stale` / `invalid_state`, true | `{reason:effect_not_succeeded_tool_call}` |
| 有活动非 barrier effect | `stale` / `invalid_state`, true | `{reason:active_non_barrier_effects}` |
| 有未释放 run pin | `stale` / `invalid_state`, true | `{reason:live_run_pins}` |
| outcome digest 三者不同时相等，或 dispute 异参/碰撞 | `conflict` / `request_conflict`, false | 无 |
| 新事实遇到已发布第六阶段 | `stale` / `invalid_state`, false | `{reason:ready_published}` |

SQLSTATE `25000` 是隔离级别拒绝，不编码成上述 object；SQLSTATE `42501` 是正常 ACL 拒绝，也不是业务响应。

新插入行只写既有 `debts` 表：`debt_id=d`、`kind=execution`、`state=open`、派生 principal、同 run/effect/fiber/episode、`evidence_ref=p_evidence_ref`、`reason_code=execution_dispute_v1`；external_obligation_id、resolved_at、resolution_ref 均为 null。不得更新 run/effect、allocator、requests、events、session 或其他表。replay、冲突和拒绝全表零写。

该入口只登记保守异议，不再次执行工具、不改变 outcome、不证明外部事实、不授 delivery 写权，也不给 fixture/producer credit。原 unknown replay 不新增债，终态后无可再 claim 的同 run 活动 effect；若实际装载的 `advance`/projection 显示可达旁路或锁环，停止 R，不放宽成任意 UUID 造债器。

## 5. 升级前置、回滚与兼容

取得 §2.2 三表 EXCLUSIVE 锁后，在同一个静态 DO 中重查；锁序与生产 `run→debt→readiness` 一致。EXCLUSIVE 排斥相关 ROW EXCLUSIVE 写锁但允许独立读，fresh 空表直接通过。升级不回填、不删改历史，不用新 helper 重算旧 digest，也不重放旧 ready。升级校验证明的是**锁下升级时刻的当前一致性**；若历史阻塞债务后来已 resolved，现有持久事实不能反推其发布时状态，因此不得宣称该校验能识别全部历史错发 ready。

对每一已存在 ready run 必须全部满足：

1. 七类债务均不存在 `open/reconciling/accepted_unknown`。
2. 恰有六条 readiness，stage_seq 为 1…6 且 stage 与 §3.1 一一对应；effect_id 唯一，readiness/effect 互指，barrier effect 属同 run 且 succeeded。第六阶段 `ready=true`，terminal/barrier digest 均为 64 位小写 hex；前五阶段 `ready=false,barrier_digest=null`。
3. run 为终态且 `ended_at` 非空；run/六阶段的 terminal digest 非空并一致，最终 barrier digest 与既有公式和六张 receipt 一致。
4. ready 的 `debt_ids` 是 canonical JSON array：每项为小写 canonical UUID 文本，按文本严格升序且无重复；其集合等于锁下当前同 run 全部债务 ID。后续 resolved 不删除 ID，不重算改写已冻结数组。
5. 任一缺前缀、额外/重复 witness、第六阶段非 ready、digest/互指异常或数组不符均拒绝升级。

发现矛盾时抛受检异常，只报告安全计数和封闭原因码；整个 migration 事务回滚，旧函数定义、ACL、数据和 ledger 完整，无孤儿。负测覆盖错 pin/清单同改、额外函数或授权、残留新对象、缺对象、旧坏 ready、marker 前异常。故障数据只放 disposable 升级库的可回滚隔离事务或独立 scratch DB，不污染正常升级，不执行存量生产变更。

## 6. 32-lane gate 合同

### 6.1 静态集合、cluster 与 LOGIN

新脚本 `v29/tests/test_g2_successor_ready.py` 独立运行，静态固定本文 32 个有序 ID、预期 B/P、M8-C 的 7 个 ID 和四个 deferred park。静态检查笛卡尔积、四个顺序、R/C 不相交且并集恰为旧 39；这只是分账检查，不是重跑 39。不得从 ignored handoff import，不复制 steer 分支，不提供 `--skip-steer`，也不再用 `rglob` 统计 INSERT 文本次数充当生产 writer 证明。mock 负例必须拒绝缺格、额外、重复、乱序、错误 terminal、错误 profile、伪 cleanup 和变造摘要。

live 只用两个 disposable PostgreSQL 18.4 cluster：

- **A**：g4v2→g4r 升级、guard/回滚、旧坏见证和 marker 异常负测。
- **B**：fresh g4r、ACL/dispute/debt_resolve 合同与 32 格。

B 参照 `test_agent_loop.py` 的 `ScratchCluster`、`open_login`、安装/activate 和 `_start` 模式独立装配 g4r，不调用硬编码 g4 的 `_open_world()`、不 monkeypatch。每格使用真实 `SessionAPI.start → RuntimeWorker`；fake model/tool 回调前相关连接必须 IDLE，不在 DB 事务内执行外部 fake IO。ACL/dispute 子测固定覆盖同参 replay、改 evidence_ref、错 digest、错误 kind/status、回滚后重试、resolved 后 replay、两种强隔离及 replay 例外、越权 SQLSTATE 42501 和全快照零写。

R29/R30 的正向前置固定为：第一次 fake model 产生一个 tool call，fake tool 成功，第二次 model final；确认真实成功 tool effect、`terminal_success`、terminal digest 已 publish、无活动非 barrier effect/未释放 run pin、无债，前五阶段逐事务提交。R31/R32 优先使用真实 fake-tool 异常 → `advance` 唯一 open execution debt → `session_refresh_run` → `terminal_blocked`，drain 到第五步；仅在该路径经诊断不可达且 R29 已证明 dispute 后，才可在另一干净 run 第五步后用同一生产 dispute 入口造债，并记录来源，禁止运行时 fixture fallback。

28 格每格新 session/run，model 直接 final，确认 terminal_success 且尚无 barrier。仅这些格允许 bootstrap 在局部事务 `SET LOCAL ROLE v29_cordis_executor` 插入 consumption-only fixture，随后提交并重读。`debt_fixture=consumption-only` 是 lane/evidence 分类，不是新表列或 producer credit。open/reconciling 直接种相应状态；resolved/accepted_unknown 必须先种 open，再由真实 operator LOGIN 用下列冻结合同调用 `debt_resolve`：

```text
schema=v29-cordis-command-request/v1, v=1, principal=operator,
request_key=每格唯一, method=debt_resolve,
payload={debt_id,resolution_kind,resolution_ref,evidence_ref}
```

resolver 锁一条 debt、按 `(debt_id,resolution_ref)` replay，不锁共同 run。每次真实 resolve 核对恰一条 resolution、主体/时间/引用和 canonical payload digest；原 resolution_ref 的相同请求回放原 resolution_id 且全表零写。accepted_unknown 仍阻塞。不得直接种 resolved/accepted_unknown，因为 `debts_resolution_shape` 要求 resolved_at 和 resolution_ref。

### 6.2 R01–R28：28 格消费矩阵

顺序不得调整，首格固定为历史反例。B 表示第六阶段拒绝、恰 5 阶段、0 ready；P 表示六阶段成功、恰 1 ready。合计 **21 B + 7 P**。

| R 索引 | open · B | reconciling · B | resolved · P | accepted_unknown · B |
|---|---|---|---|---|
| R01–R04 | `ready.delivery.open` | `ready.delivery.reconciling` | `ready.delivery.resolved` | `ready.delivery.accepted_unknown` |
| R05–R08 | `ready.dispatch.open` | `ready.dispatch.reconciling` | `ready.dispatch.resolved` | `ready.dispatch.accepted_unknown` |
| R09–R12 | `ready.inverse.open` | `ready.inverse.reconciling` | `ready.inverse.resolved` | `ready.inverse.accepted_unknown` |
| R13–R16 | `ready.compensation.open` | `ready.compensation.reconciling` | `ready.compensation.resolved` | `ready.compensation.accepted_unknown` |
| R17–R20 | `ready.execution.open` | `ready.execution.reconciling` | `ready.execution.resolved` | `ready.execution.accepted_unknown` |
| R21–R24 | `ready.cleanup.open` | `ready.cleanup.reconciling` | `ready.cleanup.resolved` | `ready.cleanup.accepted_unknown` |
| R25–R28 | `ready.settlement.open` | `ready.settlement.reconciling` | `ready.settlement.resolved` | `ready.settlement.accepted_unknown` |

每格核对原始 canonical 响应、五/六阶段、精确阻塞子集/完整快照、replay 和全表差分。P 格的 ready stage input 必须 `blocking_debt_ids=[]`，最终 `debt_ids` 必须含该 resolved fixture；B 格不得产生第六见证。既有格内附加一个混合债子测：同 run 两个阻塞加一 resolved、异 run 一个控制债；先核阻塞子集，再真实解决后核完整集合与排序。它不增加 28 格分母。

### 6.3 R29–R32：真实双参与者竞争

每格使用独立 runtime/operator LOGIN、独立 backend PID、显式 READ COMMITTED 事务；observer 是独立 bootstrap READ ONLY 连接，不取业务锁。前五步先提交并取 S0。SQL helper 分开 execute/fetch 与 commit；A 执行生产调用并返回后保持原事务打开并确认非错误事务状态，B 由受控非 daemon 线程发起另一生产调用，返回后等待主控放行才 commit。

observer 必须在 10 秒内看到 B `state=active,wait_event_type=Lock`，且 `pg_blocking_pids(B)` 直接包含 A；同时核对真实身份、同 run/debt 和 `pg_locks` 未授予锁与 A 事务/行锁。行锁等待可表现为 transactionid。只允许两个业务事务，禁止外包 G `(24,1)`、测试 holder/FOR UPDATE、触发器停顿、固定 sleep 或仅凭线程未返回。

| 索引 / ID | A 先返回且持锁；B 的真实等待 | A commit 后、B commit 后的精确结果 |
|---|---|---|
| R29 `debt_barrier.insert_before_barrier` | A=operator dispute 插入 d，持 run；B=runtime 第六阶段等 run | B 必须 B 型拒绝且精确列 `[d]`，仍 5 阶段。S1 只新增 d，S2 不再增加第六见证。原写 replay 零写，真实 resolve 后显式重试才 P 并冻结 `[d]`。 |
| R30 `debt_barrier.barrier_before_insert` | A=runtime 第六阶段发布 ready，持 run；B=operator dispute 等 run | B 必须 `stale/invalid_state/ready_published` 且零插入，重试仍拒绝。S1 只新增第六见证，S2 无新增债；原 ready 与 `debt_ids=[]` 不变。缺权限、参数错误或不可达不能替代此断言。 |
| R31 `debt_barrier.resolve_before_barrier` | A=operator 真实 resolve d，持 debt；B=runtime 已取 run、等 debt | B 锁后看到 resolved，仅一次 P 并冻结 `[d]`。S1 只含一条 resolution 和 d 的解析字段更新，S2 只含 ready 发布；原 ref replay 零写。 |
| R32 `debt_barrier.barrier_before_resolve` | A=runtime 第六阶段见 open、B 型拒绝并持 debt；B=operator resolve 等 debt | A 拒绝本身零写，先确认 5 阶段和 `[d]`；A commit 后 B 才完成唯一 resolution。S1 恢复可见的 S0，S2 只含 resolution/d 更新；无自动 ready，显式重试才 P 并冻结 `[d]`。 |

A commit 后、B 完成但未 commit 时取 S1，只允许 A 的精确差分；B commit 后取 S2，只允许 B 的精确差分。以 commit 应答和独立可见性确定顺序，不以客户端返回时刻、事务号或时钟推断。observer 还须证明 A 的未提交写不可见。R32 的显式成功重试发生在 S2 之后的另一事务，不计入 S2；S2 之前的相同拒绝重试只允许在阻塞集合未变时进行。

`lock_timeout=20s`、`statement_timeout=30s`；放行后线程 15 秒内收束。40P01、超时、断连、早退、未见等待边、commit 不明或线程异常均失败。finally 释放协调事件、取消未完成 SQL、有界 join、rollback/close，不自动重试。R29/R30 正式竞争前分别做 writer/ready 回滚子测：恢复 S0、放锁后同参可成功；子测不增加 lane。

### 6.4 全表与专域 oracle

快照覆盖既有 18 表全列和 `row_xmin`：`scopes,installs,fibers,episodes,contributions,pins,runs,effects,events,event_allocator,requests,debts,debt_resolutions,successor_readiness,session_bindings,compensation_policies,operator_approvals,operator_reconcile_windows`。逐表固定 canonical 编码、唯一键和全序；readiness 排序必须是 `(run_id,stage_seq,stage)`。

requests canonical bytes、普通 effect input、非空 outcome、event/resolution payload 均独立校验 canonical SHA-256；barrier input 使用 §3.2 专域。校验唯一键、event_allocator singleton、`global_seq` 从 1 连续、`next_global_seq=max+1`（空表为 1）、run entity_seq 单调连续。idempotent/no-op 必须 18 表完全相等，不只比行数。

writer 成功只允许新增 d；resolve 只允许新增一条 debt_resolutions，以及同一 d 的 state、resolution_ref、resolved_at、updated_at、row_xmin 变化。最终 ready 同样执行六步 witness、digest、回放和全表差分证明。其他表、旧行、session binding 和其他 run 必须不变。publish 回滚恢复及 replay 无分配沿用 core-matrix 检查方式。失败只公开 lane 和封闭原因码，不输出完整响应 repr、凭据、DSN 或私有内容。

静态模式不开数据库、不打印 live lane，唯一末行：

```text
[passed] g2-successor-ready; live=no; lanes=0; cleanup=not_applicable
```

live 每格全部断言完成后才打印 `[lane] <原始ID> pass`，必须恰 32 条、ID 唯一且顺序为 R01–R32；不得出现 39 或 M8-C marker。唯一末行：

```text
[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass
```

两个 cluster 无论成败均记录创建数和 cleanup；最终 cleanup 必须逐项证明 `pg_ctl_returncode=0`、postmaster PID absent、root/socket removed、destroyed。R0 不执行上述 static/live gate。

## 7. 旧 39 的 32+7 分账与四个 deferred park

R 独占 `G2-PARK-SUCCESSOR-READY` 的 28+4 格。M8-C 独占 `G2-PARK-SUCCESSOR-CREATION` 的下列 7 格，本项不调用、不改 `session_steer`，不发这些 marker：

```text
dual_steer.same_key_same_bytes
dual_steer.same_key_different_bytes
dual_steer.different_keys
steer_order.steer_before_barrier
steer_order.barrier_before_steer
steer_order.steer_before_resolve
steer_order.resolve_before_steer
```

R/C 的代码集合为 32+7，并集才是历史 39；历史 38 个未运行格不得在 R 中补记为通过。

下列四项始终保留 **deferred/not_run**，不得转 NA、从分母删除或借 R 的 fixture/dispute 兑现实装：

| Park | 本项固定边界 |
|---|---|
| `G2-PARK-DELIVERY-COMPLETION` | G8 declaration/completion、真实 delivery writer 与完成矩阵仍未交付 |
| `G2-PARK-DEBT-MATRIX` | cleanup/compensation/settlement/delivery 生产者及完整恢复矩阵仍未交付 |
| `G2-PARK-EXTERNAL-INVERSE` | 可信外部观测、执行和 crash-window 合同仍未交付 |
| `G2-PARK-FRESH-INSTALL` | 受控 fresh-execution admission 或版本化禁止仍未交付；g4r schema fresh install 不等于此 park 完成 |

R 通过也不重算历史 M9：原 22 行、marked rows、v1/v2 scope 和 `9/2/4/7` 不改写。后续独立 M9 binding revision 才可能依据新实证更新非 pinned 附件；R 本身不宣称 integrated/full G2 closed。

## 8. 实际源合同核对索引

以下位置已在 R0 对照，后续实现不得仅凭本文复述绕过源核对：

- `v29/cordis/schema_v1.sql:367–420,508–566,655–757,789–812`：run/effect 实际列和约束、七类/四态、resolution shape、runtime SELECT 与 operator API-only 边界。
- `v29/cordis/schema_v2_base.sql:28–31,63–96`：`principal_id(md5(login))`、canonical `respond` 与 `error_v1` 的不同形状。
- `v29/cordis/schema_v2_adaptations.sql:1331–1369,1384–1441,2669–2752`：unknown debt 域、成功 outcome/digest 持久化、tool effect 继承 run owner、真实 resolver 锁/replay/ACL。
- `v29/runtime/schema_v1.sql:68–84,187–201,247–272,975–1042,1045–1259,1261–1324`：g4 error、terminal snapshot、model effect owner、terminal shape、六阶段实现和既有 owner/grant。
- `v29/runtime/barrier.py:13–125`：六阶段常量、四个 domain 和 `verify_stage_response` 的 replay 辅助边界。
- `v29/runtime/worker.py:54–104`；`v29/tests/test_agent_loop.py:38–159,184–241,387–407`：fake settlement 的真实形状、SqlDriver commit 边界、LOGIN/装配和成功 tool 路径。
- `v29/tests/cordis_b5_fixture.py:70–110,232–234,379–447`：18 表快照、Python principal 派生、动态 LOGIN 与唯一 group membership。
- `v29/runtime/migrations.py:19–33`；`v29/migrations.py:164–220,748–843,1681–1729,1900–1977,2036–2079,5199–5250,5711–5721`：registrar、profile、对象探测、guard 分派和 unknown probe 现状。
- `prompt-exports/g2-m8-handoff-2026-12-25/v29-g2-closure-m8.md:15–84` 及同目录 `test_g2_integrated_successor.py:37–70,180–281,330–404,510–564`：历史首败、39 个精确 ID、旧竞争缺口和四个 deferred park；仅作历史/分账证据，不作为新 gate import 或 live source pin。

**开放设计决策：无。** R1–R4 按既定顺序串行实施；任何实际旁路、无法满足的同 run 绑定或锁环都是停止并报告的技术缺口，不得通过扩大权限、测试代锁或重写 frozen writer 消除。
