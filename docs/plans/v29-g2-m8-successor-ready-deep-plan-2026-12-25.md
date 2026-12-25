# V29 G2 M8-R · Successor Ready Deep Plan（2026-12-25）

**状态：实施计划，未实施、未验收。** 生产字节规划基线为 `/Users/wxl/Projects/pg-agent` 的 `main@2a794e1`；本计划单独提交后 HEAD 会前移，但不得改变任何生产字节。Orchestrate 必须记录实际 HEAD，并确认相对 `2a794e1` 的差异仅为本计划。唯一目标是完成 `G2-PARK-SUCCESSOR-READY` 的生产修复与 **32 条 live lane**：28 格 readiness 消费矩阵和 4 格 debt/barrier 真实竞争。G2-Core 的历史结论仍是 closed 9/9，integrated 仍是 incomplete；本项不宣称 integrated/full G2 closed。

本文由 `docs/designs/v29-g2-m8-successor-ready-deep-plan-2026-12-25.md` scaffold 扩充而来。本次只新增这份计划：不调用 `context_builder`、不派子代理、不运行 live gate、不改生产代码、不改 scaffold、不提交、不推送。下文文件、合同、命令与计数均为未来实施约定，历史实测另标。

## 1. 现状、结论与证据

### 1.1 必须修复的生产语义

在新的 `g4r` 链上，只有终态、前五阶段和原有安全条件全部满足，且该 run 的七类债务均无阻塞状态，才允许一次性发布 `ready_for_successor`。读到已提交阻塞债务必须拒绝；ready 先发布后到达的新执行债务必须由真实生产入口拒绝，不能改写已发布见证。**28 格证明消费，4 格证明真实写入/解决与发布的相对顺序；两组缺一不可。**

| 证据（相对仓库根） | 已核实事实与实施含义 |
|---|---|
| `docs/plans/v29-g2-closure-deep-plan-2026-12-25.md` §6/§7/§9 | 原 M8 是 39 格，拆为 successor-ready、successor-creation 和四个 deferred park。单业务 reducer 仍是 `advance(uuid,bytea)`；补缺只能用版本化窄授权入口，不改 frozen writer，不新增通用 DML。D-G2-10/17 保持 closed，D-G2-15/18 保持 accepted C；不重开 M2 Driver、M3、G3 的证明边界。 |
| `docs/reviews/v29-g2-closure-result-v2-2026-12-25.md:1–40,51–95`；`docs/reviews/v29-g2-deviation-ledger.md` §11–12 | §12 的 `c00581a3ac85077cd737e399dda4d7d023f59dfe`、run `5769843d-db20-49fa-a42f-5bcc3cdcf952` 才是最终 M9 观测，不是 §11 的 `ee37792…`，也不是当前 main 重跑。Core **closed 9/9**，integrated **9/2/4/7**（pass/partial/not_run/NA）；base 八门仍是 `2/2/11/7`。M8 红文件未进入该 source binding。 |
| `prompt-exports/g2-m8-handoff-2026-12-25/v29-g2-closure-m8.md:15–84`；同目录 `test_g2_integrated_successor.py:37–70,180–281,330–404,510–564` | 旧 `843c95e…` 工作线首格 `ready.delivery.open` 中，全债 `debt_ids` 含一项而 `blocking_debt_ids=[]`，仍提交第六阶段。只进入 1 格，**0/39 完整通过，38 未运行**。旧 G4 43、M6 47 绿不覆盖此缺陷；steer 重查风险未裁决，不能报成第二次实测失败。 |
| `v29/runtime/schema_v1.sql:1045–1259`；`v29/cordis/schema_v1.sql:655–757` | `debts_kind_closed` 有七种，blocking helper 只列六种。`barrier_stage` 锁 run、先回放已存阶段，drain 排除非 barrier 的 ready/claimed，teardown 检 live pins；第六阶段先判阻塞，再另查**全部**同 run 债务。仅修最终数组无效。replay 当前省略 `stage_input`，oracle 必须按持久 effect 和 barrier domain 校验，不能要求 committed/replay 字节相同。 |
| `v29/cordis/schema_v2_adaptations.sql:1331–1369,2669–2752` | unknown effect 按 effect 派生同 run execution/dispatch debt，inverse 分支没有 run；`debt_resolve` 校验 operator、锁一条 debt、以 `(debt_id,resolution_ref)` 回放，无共同 run 锁。FK、普通 SELECT 或测试外加 G `(24,1)` 锁都不能替代双向串行化。 |

### 1.2 分账：原 39 = 本项 32 + M8-C 7，不移走分母

- R01–R28 对应 `park_successor_ready.rc_debt_kind_state_matrix`；R29–R32 对应 `park_successor_ready.rc_debt_barrier_lock_order`。R 编号只供文档索引，live marker 使用 §5 原始 ID。
- M8-C 独占 `G2-PARK-SUCCESSOR-CREATION`：`dual_steer.{same_key_same_bytes,same_key_different_bytes,different_keys}` 与 `steer_order.{steer_before_barrier,barrier_before_steer,steer_before_resolve,resolve_before_steer}`，共 3+4=7。本项不调用、不改 `session_steer`（`v29/runtime/schema_v1.sql:800–839`），不发这些 marker，也不提供 `--skip-steer`。
- 新脚本静态固定 32 个 ID，并只用常量核对 R/C 不相交、并集恰为旧 39；**不是本次重跑 39**。新脚本不从 ignored handoff 路径 import，不复制其 steer 分支。handoff 原字节保留为历史证据，不移动、不清理。
- 四项仍为 **deferred/not_run**：`G2-PARK-DELIVERY-COMPLETION`（G8 declaration/completion）、`G2-PARK-DEBT-MATRIX`（cleanup/compensation/settlement/delivery 生产者及完整恢复矩阵）、`G2-PARK-EXTERNAL-INVERSE`（可信外部观测、执行和 crash 窗口）、`G2-PARK-FRESH-INSTALL`（受控 admission 或版本化禁止）。不转 NA，不伪造 production delivery writer，不把 ready 等同 delivery 完成、后继创建或外部发送。

### 1.3 已决方案与被拒绝替代

1. 选择 additive migration 13 + 新 `g4r` profile；拒绝改 frozen step 9 或让旧 profile 静默获得新语义。
2. 选择最小、版本化的 **execution dispute** 生产入口支撑后发债务；拒绝测试 fixture、外包 G 锁、通用造债器和 delivery producer。该入口只证明 execution debt 的真实写入/拒绝，不兑现 G8 或其它 debt producer。
3. 选择 `run → debts` 的 ready 锁序和 `run → insert` 的 writer 锁序，保留 resolver 的 `debt → resolution/update`；拒绝在 resolver 中反向加 run 锁、修改 step 7，或仅靠锁 run 解决 resolver 竞争。
4. ready 先提交后，新事实返回稳定 stale，已发布 witness 不变；拒绝重写 ready、后补债务或把 late debt 当作可放行状态。

## 2. Successor contract、migration 13 与 g4r

### 2.1 合同、注册与显式依赖

发布 `docs/designs/v29-g2-successor-ready-v1.md`，固定拒绝语义、ACL、升级前置条件、锁图、lane/oracle 和 39→32+7 映射。保持现有 barrier ABI、六阶段、摘要域和 replay 形状；新增 `0013_runtime_successor_ready`，artifact 为 runtime `registrar_file` 的 `schema_v2_ready.sql`，文件以既有 begin/end 分隔符封装一个 step。

- `v29/runtime/migrations.py:19–33` 只追加不可变 `MigrationStep`；`v29/migrations.py:164–220` 追加相同 metadata，三个策略位沿用 step 9 的 `True,False,False`。两处都必须写 **`depends_on=(9,11,12)`**：9 提供被替换的 barrier；11 经 10 保留 new-attempt 策略；12 保留 settlement projection。后两条是把完整 g4v2 作为可升级产品基线的显式约束，不暗示 barrier 调用 projection。现有 9→5/7/8、11→10→8、12→7/8 不变；不得按版本连续性推断依赖，版本 6 仍保留 deferred hole。
- `G4R_REQUIRED_VERSIONS = tuple(sorted(set(G4V2_REQUIRED_VERSIONS) | {13}))`；同步 `REGISTRY_PROFILE_REQUIRED_VERSIONS`、`REGISTRY_PROFILE_ALLOWED_VERSIONS`、`_check_profile_registration` 和 `_load_step_registry` 白名单（`v29/migrations.py:793–843`）。`current` 由真实 registrar 自然发现 13，仍允许稀疏测试注册，不把 13 变成 G1 必需；normalize 仍在 profile 过滤之前（`:748–790`）。这是 registry profile，**不增加 `accept --profile g4r`，不注册第九个 base gate**。

| profile | 必须保持/新增的版本集（应用顺序） |
|---|---|
| g1 / g2 / g3 / g4 | `1,2,3,4,5` / 前者加 `7` / 再加 `8` / 再加 `9` |
| g3v2 / g4v2 | g3 加 `10,11` / g4 加 `10,11,12` |
| **g4r** | `1,2,3,4,5,7,8,9,10,11,12,13`，即完整 g4v2 加 13；g4v2 本身不变成 g4r |

旧 g1/g2/g3/g4/g3v2/g4v2 的 required/allowed 集、frozen step 9 及其 manifest/pin 均不变。合法 13 在旧 profile 中被过滤；带 13 的 ledger 用旧链读取应报 `missing_registrar`，不是 `unknown_higher_version`。

### 2.2 unknown probe 移到 14

`v29/migrations.py:5711–5721` live 负探针改为 `14,'0014_unknown'`，说明保持“版本 10–13 已注册，14 无 catalog 名称”。`v29/tests/test_contracts.py:1493–1502,1551–1557` 的 current/g1 假 registrar、ledger 值、名称、说明和错误文本同步为 14。未知声明仍报 `unknown version 14`，ledger 仍报 `unknown_higher_version`。

另加固定负例：错 domain/filename/name/deps、重复 13、缺 9/11/12、插入 6、错 digest；并正测合法 13 在旧 profile 过滤、在 g4r 必须存在。不得全局替换数字 13，也不得把 14 加入任何 profile。

### 2.3 guarded DDL manifest、pin 与对象存在性

1. 旧 `v29/runtime/guarded_ddl_manifest.json:28–43,135–153` 只读：step 9 的 26 functions、6 stub replacements、trigger/columns 和 `f6f2d0c14704d5e6754ca41039437a18a4c16567ffdca06545a6320d971a79ac` 不动。
2. 新增 `v29/runtime/guarded_ready_manifest.json`，闭字段固定为 `schema/version/step_name/depends_on/step_sha256/owner/functions/replacements/acl/object_delta`：`schema=v29-g4r-guarded-ready-manifest-v1`、version 13、step_name `0013_runtime_successor_ready`、deps `[9,11,12]`、owner `v29_cordis_executor`。`object_delta` 明确零新增表/列/触发器/旧 stub；`replacements` 恰为两个既有签名，`functions` 恰为三项。`step_sha256` 取 `_extract_delimited_sections` 产生的 step buffer 经 `_sha256_text`，不是带边界的整文件；实施时按最终字节计算并固定在 guard 常量/manifest，审查 diff，执行时不得自动采信现树。
3. DDL 函数白名单恰为 `v29_cordis` 下两项 `CREATE OR REPLACE`：`g4_barrier_blocking_debts(uuid)`、`barrier_stage(uuid,text)`，以及一项新 `CREATE FUNCTION g4_report_execution_debt(uuid,uuid,text,text)`。保持旧 owner、参数名/返回型、volatility、security、固定 search_path 和 ACL；helper 不授予业务角色，barrier 仅既有 runtime EXECUTE，新 writer 仅 operator EXECUTE（owner 固有权限不另计）。三函数显式 ALTER OWNER、REVOKE PUBLIC；barrier 精确 GRANT runtime，writer 精确 GRANT operator。禁止新表权限、角色继承扩张、通用 grant 和 manifest 以外的 owner/ACL 语句。
4. 参照 `v29/migrations.py:4992–5036,5199–5250` 实现专属 loader/validator：JSON 用 duplicate-key-rejecting 解析，拒绝未知/缺失字段、错版、错签名/数量、重复函数、非预期语句、动态 SQL 和额外授权。逐条比 `_scan_guarded_step_functions`、固定 pin、manifest、`step.digest` 和实际字节。`_apply_one_step`（`:2036–2079`）在执行 13 前**无条件**分派 `_validate_g4r_guarded_step`，不允许删光函数的变体落入非函数豁免，也不借用 step 12 的 effects/runs 禁止规则。保持默认 body checking；静态对照 step 9 两函数，只容许 §3 指定差异及替换声明，不重写 allocator。
5. `_object_names` / `_validate_ledger`（`:1681–1729,1925–1977`）对 unmarked step 会探测已存在名称。仅对 unmarked 13 排除已由 9 拥有的两个替换签名，仍探测新增 writer；**不把两个名字塞进全局 `_declared_stub_names()`**，以免削弱 step 9。marked 9 仍查旧对象；marked 13 复核三签名、规范化定义、owner、security/volatility/search_path 与有效 ACL，不能只用 loose name。应用前核实 step 9 前身和 ACL，拒绝未标记的先行替换；应用后及 no-op 重读做同类 catalog 校验。保留 `object_without_marker`、`object_missing`、`missing_dependency` 等分类。
6. step 内允许一个受整步 digest 约束的静态 `DO` 块做升级校验，以及固定顺序 `LOCK TABLE v29_cordis.runs, v29_cordis.debts, v29_cordis.successor_readiness IN EXCLUSIVE MODE`；除此之外不新增可执行对象。EXCLUSIVE 排斥相关 ROW EXCLUSIVE 写锁但允许独立读，锁顺序与生产 `run→debt→readiness` 一致。fresh install 上空表校验直接通过。

### 2.4 升级数据前置条件与回滚

升级不回填、不删改历史。取得 §2.3 表锁后重查：

- 任何 ready run 不得同时存在七类中任一的 `open/reconciling/accepted_unknown` debt。
- 每个 ready witness 必须恰有六阶段、`stage_seq=1…6`、唯一 effect 互指、非空 terminal/barrier digest，且第六阶段 `ready=true`；任何第六阶段非 ready、缺前缀或重复 witness 均拒绝。
- ready 冻结的 `debt_ids` 必须是 canonical JSON array、文本 UUID 升序且无重复，并等于当前同 run 全部债务 ID 集；阻塞子集可以随后 resolved，但 ID 不得凭后期重算改写。
- 不用新 helper 重算旧 stage digest，不重放旧 ready，避免把旧错误见证“修复”成新事实。发现矛盾时抛出受检异常并报告安全计数，整个 migration 事务回滚。

负测错 pin/清单同改、额外函数或授权、残留新对象、缺对象、旧坏 ready、marker 前注入异常；回滚后旧定义、权限、数据和账本完整，无孤儿。正常 g4v2→g4r 只应用 `[13]`；fresh g4r 应用完整 12 步；再次应用返回 `[]`。从 `schema_migrations` 实读全部 `(version,name,digest)` 核对，不只读测试常量。仅在 disposable 升级库测试，不执行任何存量生产变更。

## 3. 生产线性化与最小 late-debt writer

### 3.1 blocking helper、ready 与 resolver

- `g4_barrier_blocking_debts` 继续 SQL STABLE，匹配同 `run_id` 的 `delivery,dispatch,inverse,compensation,execution,cleanup,settlement` 和 `open,reconciling,accepted_unknown`，按 `debt_id::text` 升序，无项为 `[]`。`resolved` 不阻塞，但必须留在 ready 的全债快照。前五阶段 `blocking_debt_ids=[]`，不提前阻塞；helper 同时服务拒绝与 stage input，不能只修一处调用。
- `barrier_stage` 保持 VOLATILE、现有 run `FOR UPDATE` 和 published replay 优先级。仅在未发布第六阶段、前置条件通过后，按 `debt_id::text` 升序以独立 `SELECT … FOR UPDATE` 锁住同 run **所有** debt 行，再以**下一条 SQL**重新调用 helper。锁语句不在 aggregate 上加锁，不用 `SKIP LOCKED`、`NOWAIT` 或等待前缓存；同事务重新取 stage input、全部 ID，并原子写 effect+receipt。阻塞返回结构化拒绝，事务结束前不释放行锁。
- 新 writer 与第六阶段首次发布只接受 READ COMMITTED；检测 REPEATABLE READ/SERIALIZABLE 时以 SQLSTATE `25000` 拒绝且零写，防止等待 run 后仍看不到新插入。已发布纯回放不重算，也不因强快照隔离改写见证。新增静态/live 负例覆盖两种隔离级别和 replay 例外。
- 锁图：writer `run → 检查/插入`；ready `run → debt[升序] → 重读判定 → 发布或拒绝`；旧 resolver 仅 `debt → resolution/更新`，无回取 run，因而双序可直接相遇。每事务只做一次竞争操作，不串接逆序写。run 锁解决新增行空集，debt 锁解决 resolver 不锁 run，二者不能互代；不把 STABLE helper 变为带锁函数。

### 3.2 最小真实 execution-debt authority（新增合同）

旧 `advance` 的 unknown 已与 effect 同步落债；drain 后没有可再次 claim 的 effect。不能再跑一次 unknown、改回 claimed、借另一 run、手工 INSERT 或只展示 run 锁。选择 **operator 对已结算工具执行提出有据异议**，不解释为再次执行或改变 outcome。它只允许在 ready 前登记保守阻塞；若实装无法满足以下同 run 绑定，停止 R，不放宽成任意 UUID 造债器。

| 项 | v1 固定语义 |
|---|---|
| 入口 | `v29_cordis.g4_report_execution_debt(p_run uuid,p_effect uuid,p_outcome_digest text,p_evidence_ref text) → bytea`，VOLATILE SECURITY DEFINER，固定 `search_path=pg_catalog,v29_cordis,pg_temp`，对象全限定。先验证 `session_user` 属 `v29_operator`，principal 由 `principal_id(session_user)` 派生。生产 operator 可直接调用，不用测试开关、bootstrap 或第二业务 reducer。 |
| 参数 | 拒绝 NULL、非 64 位小写 hex outcome digest、长度不在 1…128 或全空白的 evidence ref。evidence_ref 是审计引用，不是已认证外部观测；不接收任意事实 JSON、kind、state 或 principal。 |
| 事实绑定 | 锁指定 run 后另句重读：`ended_at` 非空、`status=terminal_success`、`terminal_digest` 已 publish；指定 effect 必须属同 run、属 run 的 owner fiber/episode、`kind=tool_call/status=succeeded`，无活动非 barrier effect 和未释放 run pin。重新计算 `canonical_json(effect.outcome)` 的 SHA-256，并与存储及实参 digest 同时相等。跨 run、错 kind/status/digest 均拒绝；所有关联由 effect/run 推导。 |
| 唯一性 | 每个成功 effect 的 dispute 域恰一条，UUID 为 `md5('v29.debt.execution_dispute.v1/' || effect_id规范文本)::uuid`，与 unknown 域分离；reason 固定 `execution_dispute_v1`。同 run 锁内按 ID 比全绑定：kind/reason/principal/run/effect/fiber/episode/evidence_ref，并重核不可变 outcome digest。完全相同返回原 ID `replay`，即使已 resolve/ready 也不重开；异参或碰撞返回 `conflict/request_conflict`。可用 conflict 后全行比对，但绝不 `DO NOTHING` 后盲报成功。 |
| 新事实 | 无同事实时，锁后另句检查同 run 是否已有第六阶段；已 ready 返回 `ok=false,disposition=stale,error.code=invalid_state,error.detail.reason=ready_published`，不落债或 receipt。否则只新增一条 `execution/open`，保存 evidence_ref，返回 `committed`。不更新 run/effect、allocator、requests、events 或 session，不引入外部 ledger，不授 delivery 写权。 |
| 返回 | 成功 canonical object 恰为 `{v:1,ok:true,disposition:committed|replay,run_id,effect_id,debt_id}`，不带可变 state。错误恰为 `{v:1,ok:false,disposition,error}`，沿用 `g4_session_error`：坏形状 `invalid/invalid_args(false)`；缺对象或跨 run `invalid/not_found_or_denied(false)`；摘要不符 `conflict/request_conflict(false)`；非目标状态 `stale/invalid_state(true)`，其中 `ready_published` 为 `false`；无 operator 组的防御性拒绝为 `invalid/permission_denied(false)`。正常 ACL 无 EXECUTE 必须是 SQLSTATE `42501`，不能映射成 pass。 |

插入双序使用相同正向前置：真实 `SessionAPI.start → RuntimeWorker`，fake model 第一次产生一个 tool call、fake tool 成功、第二次 model final；确认真实成功 effect、终态、无活动非 barrier effect/未释放 run pin、无债，前五阶段已逐事务提交。用库中 outcome 独立计算摘要，R29/R30 仅交换先手顺序。

resolve 双序优先沿用 handoff `production_debt_run`：真实 fake tool 异常 → `advance` 产生唯一 open execution debt → `session_refresh_run` → `terminal_blocked`，确认已 drain 到第五步。若该路径确有活动项无法到达，先诊断；仅在 R29 已证明新入口后，才可改用同一生产 dispute 入口在另一干净 run 第五步后制造 open debt，作为 R31/R32 共同前置并记录来源。不得在运行中 fallback 到 fixture。

**边界检查**：对 g4r 实际装载的 `advance`/projection 复核终态后不可新 claim/追加同 run活动 effect，原 unknown 重放不得新增债；runtime/loader/PUBLIC 无 writer EXECUTE，operator 无表 DML。另测同参重放、改引用、错摘要、错误 kind、回滚重试、已解决后重放、强隔离和越权调用的全快照。若发现可达旁路或锁环，停在 R，单列后继修复；不承诺 G8 将来 writer 自动遵守此协议。

## 4. 测试装配与原 39 gate 拆分

新脚本 `v29/tests/test_g2_successor_ready.py` 独立可运行。静态固定 32 个有序 ID、预期结果、C 的 7 个 ID 和四 deferred；独立检查笛卡尔积、四个顺序、R/C 交并集、profile/链、签名和 guard 反例。删除旧 `rglob` 统计 INSERT 文本次数的假证明。检查 mock 的缺格、额外、重复、乱序、错误 terminal、错误 profile、伪 cleanup、变造摘要均被拒绝。静态模式不开数据库、不打印 live lane。

- live 固定两个 disposable cluster：**A** 做 g4v2→g4r 升级、回滚/guard/旧坏见证负测；故障数据只在可回滚隔离事务或独立 scratch DB，不能污染正常升级。**B** 做 fresh g4r、ACL/入口合同与 32 格。无论失败与否，记录各自创建数和 cleanup。
- B 复用 `v29/tests/test_agent_loop.py:184–241` 的 LOGIN、安装激活与 `_start` 模式，在本脚本独立装配 g4r；不直接调用硬编码 g4 的 `_open_world()`，不 monkeypatch。按 `:387–407` 的真实工具路径核验成功调用；所有 provider/tool fake 回调前相关连接必须 IDLE，外部 fake IO 不在 DB 事务内。
- 28 格每格新 session/run，模型直接 final，确认 `terminal_success` 且尚无 barrier。只在这些格允许 bootstrap 局部 `SET LOCAL ROLE v29_cordis_executor` 插入 `debt_fixture=consumption-only`，写后提交并重读。open/reconciling 直接种相应状态；resolved/accepted_unknown **先种 open**，再由真实 operator 以 canonical `v29-cordis-command-request/v1`、`method=debt_resolve`、唯一 request_key 和 `{debt_id,resolution_kind,resolution_ref,evidence_ref}` 调用。旧 `consumption_debt` 直接种终态违反 `debts_resolution_shape`，不得沿用。
- 每个真实 resolve 核对恰一 resolution、时间/引用/主体、payload digest；原 resolution_ref 回放原 resolution_id 且全表零写；accepted_unknown 仍阻塞。参照 `v29/tests/test_terminal_barrier.py:85–130`，但 fixture 不获得 producer credit。
- 原 `competition_lane` 的 insert-first/resolve-first 是串行，barrier-first insert 是另一 run 的 `_lock_run` 加不可达终止，barrier-first resolve 是测试 holder 锁。四段全部替换为 §6；只保留 PID 观测思路，不保留代锁、daemon 遗留、无条件 commit 或 steer 段。每项附加断言归属原 lane 或启动自检，不另增分母。

## 5. 32 lane 精确枚举与结果

从 R01 到 R32 串行执行。**B**：第六阶段拒绝，恰 5 条持久阶段、0 ready；**P**：六阶段成功，恰 1 ready。共 **21 B + 7 P**。首格固定为历史反例，不能调序避红。

| 索引 | open · B | reconciling · B | resolved · P | accepted_unknown · B |
|---|---|---|---|---|
| R01–04 | `ready.delivery.open` | `ready.delivery.reconciling` | `ready.delivery.resolved` | `ready.delivery.accepted_unknown` |
| R05–08 | `ready.dispatch.open` | `ready.dispatch.reconciling` | `ready.dispatch.resolved` | `ready.dispatch.accepted_unknown` |
| R09–12 | `ready.inverse.open` | `ready.inverse.reconciling` | `ready.inverse.resolved` | `ready.inverse.accepted_unknown` |
| R13–16 | `ready.compensation.open` | `ready.compensation.reconciling` | `ready.compensation.resolved` | `ready.compensation.accepted_unknown` |
| R17–20 | `ready.execution.open` | `ready.execution.reconciling` | `ready.execution.resolved` | `ready.execution.accepted_unknown` |
| R21–24 | `ready.cleanup.open` | `ready.cleanup.reconciling` | `ready.cleanup.resolved` | `ready.cleanup.accepted_unknown` |
| R25–28 | `ready.settlement.open` | `ready.settlement.reconciling` | `ready.settlement.resolved` | `ready.settlement.accepted_unknown` |

| 索引 / ID | A 在事务内先返回，B 发起真实 SQL 并等待 | A 提交后 B 的结果与最终读回 |
|---|---|---|
| R29 `debt_barrier.insert_before_barrier` | operator dispute 插入一条 d，runtime 第六阶段等 run | B 必须拒绝并精确列 `[d]`，5 阶段；原写 replay 零写，真实 resolve 后再调第六阶段成功，冻结 `[d]`。 |
| R30 `debt_barrier.barrier_before_insert` | runtime 第六阶段 ready，operator dispute 等 run | B 必须 `stale/invalid_state/ready_published`，重试仍拒绝；无新债，原 ready 与 `[]` 不变。不得以不可达、缺权限或参数错误充当后发拒绝。 |
| R31 `debt_barrier.resolve_before_barrier` | operator 真实 resolve d，runtime 第六阶段等 debt | B 见 resolved，仅一次发布并冻结 `[d]`；一条 resolution，原 ref replay 零写。 |
| R32 `debt_barrier.barrier_before_resolve` | runtime 第六阶段见 open，返回 B 型拒绝仍持 debt；operator resolve 等 debt | 先确认 5 阶段零写拒绝及 `[d]`，后者再提交唯一 resolution；无自动 ready，显式重试才到 6、冻结 `[d]`。 |

## 6. 真实竞争与独立 oracle

### 6.1 两个参与者 + 一个只读观察者

1. 每格独立 runtime/operator LOGIN、独立 backend PID、显式 READ COMMITTED 事务。observer 用独立 bootstrap **READ ONLY** 采样，不取业务锁。每格先提交前五步并取基线 S0。SQL helper 分开 execute/fetch 与 commit；A 只执行表中生产调用，返回后保持原事务并核对非错误事务状态。B 用独立受控非 daemon 线程发起另一生产调用，返回后等待主控放行才 commit。
2. 在 A 结束前，observer 用新快照在 10 秒内见 `pg_stat_activity.state=active`、`wait_event_type=Lock`、`pg_blocking_pids(B)` 直接指向 A、真实调用身份及 `pg_locks` 未授予锁与 A 的事务/行锁相符。记录 PID、操作、同 run/debt、锁种类和顺序；行锁等待可表现为 transactionid，不能凭表级已授锁推断。只允许两个业务事务，禁止外包 G `(24,1)`、测试 `FOR UPDATE`、旁观 holder、触发器停顿、固定 sleep 或只检查线程未返回。等不到真实等待边即失败。
3. observer 先确认未提交写不可见。A commit 成功后，B 完成但不提交，取 S1，仅容许 A 的精确差分；再提交 B，取 S2，仅容许 B 的精确差分。以 commit 应答和可见性标定顺序，而非客户端返回时刻、事务号大小或时钟。所有成功和拒绝均检查原始返回、剩余 witness、resolution、重试/回放与第三方持久读回；禁止直接在并发总差分中宣称败方零写。
4. `lock_timeout=20s`、`statement_timeout=30s`，单次放行后线程 15 秒内收束。超时、SQLSTATE `40P01`、连接断开、早退、未观察等待、commit 不明、线程异常一律红。finally 释放协调事件、取消未结束 SQL、有界 join、rollback/close，两边异常都记录；不得把取消当拒绝或自动重试。R29/R30 首次正式竞争前分别做 writer、ready 回滚子测：恢复 S0、放锁后同参可成功；子测不算新 lane。

### 6.2 全表、六阶段与 barrier 专域 oracle

- 复用 `v29/tests/cordis_b5_fixture.py:71–110,919` 的 18 表全列快照（含 `row_xmin`），按 `v29/tests/test_g2_lifecycle_recovery.py:445–504` 做 canonical、唯一键、全序和 allocator 校验，在新 gate 内按表适配。`successor_readiness` 唯一键是 `(run_id,stage)`，排序必须是 `(run_id,stage_seq,stage)`，不能按阶段名字母排序。requests canonical bytes 校验 SHA-256；普通 effect input、非空 outcome、event/resolution payload 校验 canonical SHA-256；barrier input 用下述专域。检查唯一 singleton、global_seq 从 1 连续、next=max+1（空表为 1），run entity_seq 单调连续。idempotent/no-op 必须全表完全相等，不只比行数。
- 每阶段 `drain→recheck→assemble→publish→teardown→ready_for_successor` 逐次提交并读回：仅允许一条 succeeded barrier effect 与一条同 run/stage readiness，seq=1…k、effect_id 唯一且互指，前缀 receipts 每条为 `{stage,seq,effect_id,digest}`。前五条 `ready=false,barrier_digest=null,debt_ids=[]`。只有 publish 可首填 run.terminal_digest，并恰一条关联 run receipt event、singleton 前进 1；原 digest 相同则不重写。对照 `v29/tests/test_g2_core_matrices.py:1245–1271` 验证 publish 回滚恢复及 replay 无分配。其他表、旧行、绑定和其他 run 全不变。
- 从独立 run 事实重建 terminal snapshot `{status,scope_id,driving_generation,waiting_interaction_id}`（`v29/runtime/schema_v1.sql:187–201`）；result 存在时取 canonical SHA-256，否则 null。定义 `H(domain,x)=SHA256(UTF8(domain) || NUL || canonical_json_bytes(x))` 的小写 hex：snapshot 用 `v29.snapshot.v1`；stage input 为 `{run_id,stage,terminal_status,terminal_result_digest,terminal_digest,blocking_debt_ids}`，用 `v29.barrier-input.v1`；effect UUID 复算 `md5('v29.barrier.effect.v1/' + run_id + '/' + stage + '/' + input_digest)`；receipt 用 `v29.barrier-stage.v1` 对 `{run_id,stage,stage_input_digest,effect_id}`；最终用 `v29.barrier.v1` 对 `{run_id,terminal_digest,ordered_stage_receipts,debt_ids,ready:true}`。不拿被测 SQL helper 当独立期望。
- **B** 原始 canonical 恰含 `{v:1,ok:false,disposition:stale,stage:ready_for_successor,error}`；`error.code=blocked_unknown`、`retryable=true`，detail 恰为 `{debt_ids:[…]}`，ID 精确等于文本排序的同 run 阻塞子集。无第六 effect/row/分配，重试仍相同拒绝且零写。**P** `ok=true,disposition=committed,ready=true`，input 阻塞集空，冻结完整同 run 有序 ID（含 resolved，不含他 run）。在既有格内附加一个混合债子测：同 run 两阻塞+一 resolved、异 run 控制债，先核阻塞子集，再真实解决后核完整集合和排序；单债断言先独立完成，不改变 28 格分母。
- 每条首次成功响应必须带 `stage_input`，持久 effect.input 与之相等。逐阶段 exact replay 先检查 canonical bytes 和**准确字段集**：期望是首次响应去掉 `stage_input`、仅把 `disposition` 改为 `replay`；从 effect.input 重算缺失输入的摘要，与 readiness/response 对齐。不向原响应伪补字段，不要求 committed 字节原样返回。`v29/runtime/barrier.py:92–125` 的 `verify_stage_response` 可辅助，但其缺失 input 分支不能替代上述检查。已发布阶段即使债务随后解决也不重算前缀；拒绝未发布不是 replay，每次调用前后全表零写。
- writer 仅允许预期新增 d；resolve 仅允许新增一条 debt_resolutions 和同一 d 的 state、resolution_ref、resolved_at、updated_at、row_xmin 变化。逐字段验证，其他写入一律失败。锁竞争的最终 ready 同样执行六步 witness 与回放证明。所有失败只公开 lane/封闭原因码，禁止输出原脚本的完整响应 repr。

## 7. 执行索引、里程碑顺序与独占写集

**只有一个 M8-R 里程碑；R0–R4 是串行工作项，不是可分别宣称闭合或分别提交的 milestone。** 交接后前一项不并发编辑。本次规划只新增本文；实施期不重写 handoff、旧 schema/manifest、历史 result v2、M9 runner 或 pins。

| WI / 规模 | Goal / Key files（独占） | Dependencies | Done when |
|---|---|---|---|
| R0 · S | 固定 `docs/designs/v29-g2-successor-ready-v1.md`：合同、拒绝、ACL、升级、锁图、39→32+7 和四格 setup/marker | M6/M7a、历史 M9、红 handoff；HEAD/工作区基线核对 | 对照实际 effect、LOGIN、terminal shape，所有生产入口和响应字段无待定项 |
| R1 · L | 实现 §2–3：`v29/runtime/schema_v2_ready.sql`、`v29/runtime/guarded_ready_manifest.json`、`v29/runtime/migrations.py`、`v29/migrations.py`、`v29/tests/test_contracts.py` | R0 | 三函数受检，旧链/step 9 字节不变，14 负探针与 ledger 兼容，g4r fresh/upgrade 可达，writer 可由真实 operator LOGIN 调用 |
| R2 · L | 新建 `v29/tests/test_g2_successor_ready.py`：静态合同、A/B 装配、18 表 oracle、28 格 | R1 | upgrade/fresh/rollback/ACL 与 B/P 差分可验证；此时尚不能单独发 32 绿灯 |
| R3 · L | 接手同一测试文件，补 R29–R32、锁 witness、超时清理、严格 terminal | R2 | 先固定完整预期集，再全量实跑，32 个唯一通过且双 cluster cleanup=pass |
| R4 · M | 写 `docs/reviews/v29-g2-closure-m8-r.md`；仅更新 `docs/reviews/v29-g2-conformance-matrix.md` 非 marked 附录、`docs/reviews/v29-g2-deviation-ledger.md` 追加、`v29/README.md` scoped 状态 | R3 + §8 全绿 | 写实测来源、差分、保护回归、清理和 M9 影响；不回填 v2，不宣称 integrated closed；按 §9 单里程碑提交推送 |

不写 `v8/load.py`、`uv.lock`、`v29/cordis/schema_v2*.sql`、step 9/10/11/12、旧 g4 测试装配、M6/M7 oracle、生产 Session/Driver 或控制面。若新事实使写集不足，先停并列出具体缺口，不跨项偷改基线。个人项目直接指令即普通开发许可，不增加签核门槛。

## 8. 未来验收命令、预期 marker 与失败即停

以下均从仓库根串行执行；逐项核对退出码 **及** 唯一 terminal/语义后再继续，本次均未执行。先 `git status --short --branch`、`git rev-parse HEAD`，期望生产基线 `2a794e1` 之上仅有本计划的提交差异；若 HEAD 或 dirty 集另有漂移，先重估合同和 source binding，不默许沿用。`export PATH="$HOME/.cargo/bin:$PATH"`；清除 PG/provider/Python 注入环境，只用本地已有 `.venv`、PostgreSQL 18.4 Unix socket 和 fake，不联网安装。表中 argv 均逐条前置 **`.venv/bin/python `**，禁止用 pytest 替代独立脚本。

| 顺序 / argv | 必要 terminal marker 或核对项 |
|---|---|
| 1 `-m py_compile v29/migrations.py v29/runtime/migrations.py v29/tests/test_contracts.py v29/tests/test_g2_successor_ready.py` | exit 0，无业务 marker。 |
| 2 `v29/tests/test_g2_successor_ready.py` | 唯一末行 `[passed] g2-successor-ready; live=no; lanes=0; cleanup=not_applicable`；无 `[lane]`。 |
| 3a `v29/tests/test_g2_registry.py` | `[passed] v29 g2 sparse registry checks; cases=48; vectors_pass=0`。该脚本内部可运行 g2 accept，不能只凭首行忽略后续失败。 |
| 3b `v29/tests/test_cordis_port_rewriter.py` | `cordis_port_rewriter=pass cases=11`。 |
| 3c `tools/compose_schema_v2.py --check` | 唯一 JSON 行：`mode="check"`、`functions=175`、`schema_v2_sha256="ede25cddc96d91ce087866eb85fdf76ff5dea2be592945c1141b9d42e27b8fd8"`、`step_sha256="19fdd975601b20347d8e703e6cce4f65c61da4ea333c8f3cc71b8932743e4283"`。 |
| 4a `v29/tests/test_g2_evidence.py` | `[passed] v29 g2 evidence contract; cases=405 negative_matrix=pass vectors_pass=0`。 |
| 4b `v29/tests/test_g2_accept.py` | `[passed] v29 g2 accept evidence; cases=60 missing_pg_no_write=pass mode_0600=pass`。 |
| 4c `v29/tests/test_g2_cross_coverage.py` | `[passed] v29 g2 cross coverage pure validator; cases=344; vectors_pass=0`。 |
| 4d `v29/tests/test_g2_cross_coverage_v2.py` | `[passed] v29 g2 cross coverage v2 pure; cases=73; case_ids=62; negative_matrix=pass`。纯合同不代表 live 派生。 |
| 5 `v29/tests/test_contracts.py` | 首个 marker 为 `[passed] v29 contract schema static checks; cases=<R1固定实数>; coverage_rows=48; partition=5/8/35; vectors_pass=0`，随后仍调用 `accept()`（`:2535–2544`），最终必须 `migration_accept=pass_green exit_code=0 vectors_pass=5`，并核 G1 五向量和 cleanup。`<R1固定实数>` 须由新增测试的独立预期常量校验，不得从 stdout 学习。 |
| 6 `v29/tests/test_g2_successor_ready.py --live` | A/B 两个 cluster；§5 每项全部断言完成后才发 `[lane] <原始ID> pass`，精确 32 条且顺序/ID 唯一；唯一末行 `[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass`。证据记录 profile/实际链和 A/B 数；无 39 或 C marker。 |
| 7a `v29/tests/test_terminal_barrier.py` | `[passed] v29 g4 terminal barrier; cases=9; live=false`。 |
| 7b `v29/tests/test_terminal_barrier.py --live` | `[passed] v29 g4 terminal barrier; cases=43; live=true`，仍使用旧 g4。 |
| 8a `v29/tests/test_g2_lifecycle_recovery.py` | `[passed] g2-lifecycle-recovery; static_cases=50; live_cases=0; live=no; cleanup=not_applicable`。 |
| 8b `v29/tests/test_g2_lifecycle_recovery.py --live` | `[passed] g2-lifecycle-recovery; static_cases=50; live_cases=43785; live=yes; lanes=47; cleanup=pass`。 |
| 8c `v29/tests/test_g2_core_matrices.py` | `[passed] g2-core-matrices; static_cases=6345; live_cases=0; live=no; lanes=0; cleanup=not_applicable`。 |
| 8d `v29/tests/test_g2_core_matrices.py --live` | 先有 `[evidence] m7-core-matrices profile=g2 applied=1,2,3,4,5,7 command=87 coeffect=12 bypass=3630 incomplete=0 static_cases=6345 live_cases=4976`，末行 `[passed] g2-core-matrices; live=yes; lanes=3729; cleanup=pass`。static 不算 live。 |
| 9a `v29/tests/test_cordis_role_audit.py` | `[passed] v29 g2 d-g2-16 authorization audit; cases=4565; parks=0 deviations=1`。 |
| 9b `v29/tests/test_m2_command_port.py --live` | `[passed] v29 m2 command port checks; cases=610; live_cases=266; live=yes`，采用最终 M9 值而非旧 473/220。 |
| 9c `v29/tests/test_m2_driver_port.py --live` | `PASS static_cases=128 live_cases=74 mode=live`；旧角色和 projection 不扩权。 |
| 9d `v29/tests/test_settlement_projection.py` | `[passed] v29 settlement projection; cases=130`。 |
| 10 `-m v29.migrations accept --profile g2` | 唯一尾两行 `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=<UTC>` 和 `g2_evidence=pass run_id=<uuid> gates=8 cases=2585 receipt_digest=<hex> coverage_digest=<hex> matrix_row_set_digest=<hex>`；八门 96/188/82/405/1162/136/493/23，base 仍 `2/2/11/7`。 |
| 11 `tools/check_g3_regression.py --through G3-S8 --full` | `g3_regression=pass through=G3-S8 gates=26 cases=1318`、`g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true`、`g3_aggregate=pass commands=19`；G1 SHA `f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`。核对实际包含 agent-loop static/live 与第 7 项两条；缺项按相同前缀补跑并如实报告 runner 缺口。 |

上述旧计数是保护基线，不是本次实测。任何因本项合法新增的计数都必须先在独立合同/常量中解释并固定；缺格不得靠改期望值求绿。

**失败即停**：依赖缺失记 `not_run`；首个断言/命令红、count 漂移、重复/缺 marker、超时、锁链或 cleanup 不完整记 `INCOMPLETE`。停止后续业务调用，保留已过集合、首败 ID、未跑集合和实际 exit；不打印成功 terminal、不降标准、不自动重跑。修根因后换 UUID 从头验。每个新 live 脚本预算 1800s、旧 supplemental 900s、base/全量聚合按既有 runner 上限 9000s，单命令输出上限 8 MiB，含清理的外层截止；不得吞 stderr 或用管道掩盖退出码。

**清理与证据**：从 cluster 创建起注册 finally，覆盖初始化、安装和线程失败。先回收参与者、observer 和 LOGIN，再销毁本次可识别 scratch；逐 cluster 按 `v29/migrations.py:2406–2413` 核对 `pg_ctl_returncode=0` 且 `postmaster_pid_absent/root_removed/socket_removed/destroyed` 全 true。保留首因与清理失败双记录；不清理旧 evidence、来源不明资源或生产库。

先验证 `git check-ignore v29/.scratch/g2-m8-r/probe`，再用新 UUID 建 0700 私有目录、0600 文件，no-follow/独占新建，flush/fsync 后重读核摘要。记录 HEAD/tree、候选路径/模式/字节摘要、profile/ledger、UTC/argv/exit、各 lane 结果、等待边与可见性顺序、前后快照摘要和实际 cleanup。公开仅安全状态、计数、原因码和摘要，不发布原始请求/响应、工具内容、凭据、DSN 或日志。最后运行 `git diff --check`，另查新文件和 index，禁止借现存无关改动充证据。

## 9. M9 source pin 影响、收尾与发布纪律

1. **R 通过 ≠ M9 重算。** 原矩阵 22 行（9+6+7）digest `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`、v1/v2 scope、历史结果和 marked rows 不改。R review 只报告 `G2-PARK-SUCCESSOR-READY` 两条件的独立实证，历史 v2 仍是 `9/2/4/7`。将来仅绑定 R 且其余同等通过时才可能推导 `10/1/4/7`，再含 C 才可能 `11/0/4/7`，都不是 integrated closed（四 deferred 仍在）。
2. `v29/g2_cross_coverage_v2.py:30–58,516–601` 只特别排除旧 `M8_PATH`。新测试、registry、runtime `.py/.sql/.json` 和 `test_contracts.py` 会进入 tracked selector，`v29/README.md` 是 EXACT；至少新增 `v29/runtime/schema_v2_ready.sql`、`v29/runtime/guarded_ready_manifest.json`、`v29/tests/test_g2_successor_ready.py` 三条依赖记录。旧 265 条、binding-set `819a94f1b3b91c40209aacb3db4bbfb2cd08c35c364f2c138f2ceed947f09f03` 与 manifest `a308fda92bd36e76d0d3a938cfe5fbfdd520a61da3b51e78bda760a911302791` 不能证明新树。不得靠改名排除、运行中学习 pin、修改旧 runner 或复用历史 receipt 求绿；旧 v2 live 在漂移树上应拒绝，**不列为本项成功命令**。
3. **后续独立 M9 successor binding revision，非本项写集**：先定 README 最终字节和新增脚本的精确 argv/profile/32 typed lane 与两条件映射，再审查 selector 全量依赖、模式、排除自引用的候选记录、独立 scope/manifest pins；补缺格、跨 C 盗用、静态冒 live、清理和 source drift 负例。按原计划 §8–9 以新 revision 实际入口同次重跑 base、全 supplemental 和 R；提交实现后以该 HEAD、新 UUID 再验，独立重算重读后仅更新非 pinned 结果附件。不得把 `.venv/bin/python -m v29.g2_cross_coverage_v2` 冒充新 revision。任何 pinned 字节后改都需重新绑定与运行，不能重演 ledger §12 的 README 漂移。
4. R4 收尾只能如实记录本项实测、差分、清理、四 deferred 和 M9 影响。若 R 未全绿，不进入提交；若 R4 改动影响验收输入（尤其 README），先按影响范围复验再发布。
5. **单里程碑提交推送**：R 全绿 → R4 工件完成并检查最终候选字节 → `git status` → 按 R0–R4 实际路径逐项 `git add <path>` → `git status`、`git diff --cached --check`、`git diff --cached` 复核无无关文件、凭据和私有证据 → 提交 → 确认 main 跟踪 origin/main 后 `git push origin main`。一个完成里程碑立即独立提交推送，不拼入 C/M9；未完成不暂存、不提交。禁止全量 add、跳 hook、force、reset 或覆盖 evidence。

未来提交命令固定为：

```bash
git commit \
  -m "v29: serialize successor readiness with execution debt and block delivery debt" \
  -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

push 被拒先 `git fetch origin` 查分歧；需要时按仓库规则安全 rebase，并重验受影响输入，不能安全整合则停止说明。生产写入、破坏性清理等仍受仓库边界限制；disposable scratch 测试不新增 owner/activation/signoff 审批。**本次仅写计划，不执行上述实现、live、提交或推送步骤。**

## 10. 开放问题

无需要用户追加决策的开放问题。最小 dispute 合同、migration/profile、锁序、32 格分母和验收路径均已固定；若实装证明同 run 绑定、安全锁序或升级校验不可达，按失败即停记录精确技术缺口，不以扩大写集、fixture 或新增签核流程替代。
