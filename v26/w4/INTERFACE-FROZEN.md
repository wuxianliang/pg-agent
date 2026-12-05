# v26 W4 spike interface freeze

日期：2026-12-05 · 性质：spike-only 接口冻结，不是生产 schema/API/启用批准。

权威计划：`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md`。本文件只冻结跨 lane 实现接口；语义解释以该计划为准。协调者授权写面闭集在 `v26/w4/manifest/authorized_write_surfaces.json`，Lane A 的 `v26/w4/fixtures/write_surface_manifest.json` 必须与之字节内容语义精确一致（建议直接复制后再格式化保持不变）。

## 1. Schema/role 冻结

- schema：`w4spike`；普通观察 projection schema：`w4public`。
- 角色：`w4_catalog_owner` NOLOGIN；`w4_owner`/`w4_fixture`/`w4_caller`/`w4_observer`/`w4_auditor` LOGIN NOINHERIT。不得授予 runtime LOGIN 角色 catalog ownership、schema CREATE、base table DML、sequence usage 或嵌套成员路径。
- 所有函数创建后必须 `REVOKE ALL ... FROM PUBLIC`；runtime entrypoint 只 `GRANT EXECUTE` 给 `w4_owner`，fixture/probe 只给 `w4_fixture`。leaf writer 不授给任何 LOGIN role。
- lock-critical spike 表不建 FOREIGN KEY、trigger/rule/updatable view/event trigger；baseline 不得有隐式 FK 锁来源。

## 2. 表最小列

下列“最小”列可按计划补足，但不得改名或省略。所有 bigint 在证据 JSON 中用 decimal string。

- `w4spike.cordis_authority(authority_scope text PK CHECK authority_scope='w4-spike-cordis', creation_note text NOT NULL)`，恰好一行。
- `w4spike.fiber_registry(fiber_id text PK, parent_fiber_id text, retired boolean NOT NULL DEFAULT false, target_digest text NOT NULL, target_version bigint NOT NULL)`。
- `w4spike.episode(fiber_id text, episode_id text, lifecycle_state text NOT NULL CHECK lifecycle_state IN ('Active','Unloading','Closed','Retired'), committed_view_digest text NOT NULL, outcome jsonb, inverse_intake_sealed boolean NOT NULL DEFAULT false, episode_version bigint NOT NULL, PRIMARY KEY(fiber_id,episode_id))`。
- `w4spike.effect_target(target_key text PK, observed_domain text NOT NULL, owner_effect_id text NOT NULL, owner_effect_version bigint NOT NULL, payload_state jsonb NOT NULL, target_version bigint NOT NULL)`。
- `w4spike.effect_journal(effect_id text, effect_version bigint, fiber_id text NOT NULL, episode_id text NOT NULL, target_key text NOT NULL, observed_domain text NOT NULL, input_hash text NOT NULL, descriptor_digest text NOT NULL, before_owner_effect_id text NOT NULL, before_owner_effect_version bigint NOT NULL, before_state jsonb NOT NULL, after_state jsonb NOT NULL, program_order integer NOT NULL, PRIMARY KEY(effect_id,effect_version))`。
- `w4spike.inverse_ledger(fiber_id text, episode_id text, seq bigint, effect_id text NOT NULL, effect_version bigint NOT NULL, target_key text NOT NULL, observed_domain text NOT NULL, input_hash text NOT NULL, descriptor_digest text NOT NULL, descriptor_version bigint NOT NULL, before_owner_effect_id text NOT NULL, before_owner_effect_version bigint NOT NULL, before_state jsonb NOT NULL, inverse_kind text NOT NULL CHECK inverse_kind IN ('restore_before_state'), status text NOT NULL CHECK status IN ('pending','consumed','inverse_failed','compensated_unknown'), failure_code text, diagnostic jsonb NOT NULL DEFAULT '{}'::jsonb, consumed_receipt_id text, PRIMARY KEY(fiber_id,episode_id,seq))`。
- `w4spike.lifecycle_progress(fiber_id text, episode_id text, progress_index bigint, rule_id text NOT NULL, tx_kind text NOT NULL CHECK tx_kind IN ('LifecycleTx','InvokeRootTx','ProcessIntentTx','CompensationIntentTx','RetirementTx','FixtureControl'), step_key text NOT NULL, result text NOT NULL CHECK result IN ('advance','no-advance'), receipt_id text, observed_fact jsonb NOT NULL DEFAULT '{}'::jsonb, PRIMARY KEY(fiber_id,episode_id,progress_index))`。
- `w4spike.receipt_journal(receipt_id text PK, fiber_id text NOT NULL, episode_id text NOT NULL, step_key text NOT NULL, input_hash text NOT NULL, receipt_kind text NOT NULL CHECK receipt_kind IN ('lifecycle','root','compensation','defer','diagnostic'), diagnostic jsonb NOT NULL DEFAULT '{}'::jsonb)`。
- `w4spike.acquire_intent(execution_id text, attempt integer, fiber_id text NOT NULL, episode_id text NOT NULL, idempotency_key text NOT NULL, input_hash text NOT NULL, fencing_token bigint NOT NULL, settlement_status text NOT NULL CHECK settlement_status IN ('planned','claimed','dispatched','unknown','settled','not_sent'), evidence jsonb NOT NULL DEFAULT '{}'::jsonb, PRIMARY KEY(execution_id,attempt))`。
- `w4spike.compensation_intent(execution_id text, attempt integer, fiber_id text NOT NULL, episode_id text NOT NULL, inverse_seq bigint NOT NULL, idempotency_key text NOT NULL, input_hash text NOT NULL, fencing_token bigint NOT NULL, compensation_status text NOT NULL CHECK compensation_status IN ('planned','claimed','dispatched','unknown','settled','not_sent'), evidence jsonb NOT NULL DEFAULT '{}'::jsonb, PRIMARY KEY(execution_id,attempt))`。
- `w4spike.inverse_seq` 是 allocation-only sequence。
- `w4public.episode_status` 只暴露 `fiber_id,episode_id,visible_state,final_outcome`，不暴露逐逆前缀、failure diagnostic、target/progress/ledger 内容。

## 3. Runtime entrypoint 签名与锁序

所有 runtime entrypoint 都是 `w4spike` 下、`w4_catalog_owner` 拥有、`SECURITY DEFINER`、`STRICT` 可用但非强制、禁止 dynamic SQL、显式 `SET search_path = w4spike, pg_catalog`。返回类型一律 `jsonb`。签名以协调者 manifest 为准：

1. `w4ep_register_fiber(p_fiber_id text,p_parent_fiber_id text,p_target_digest text,p_target_version bigint,p_prewrite_delay_ms integer)`：authority `FOR UPDATE` → root marker → 锁后 parent/scope 检查 → leaf insert fiber + progress + receipt。
2. `w4ep_begin_episode(p_fiber_id text,p_episode_id text,p_prewrite_delay_ms integer)`：authority → root marker → fiber/episode identity check → insert episode + progress + receipt。`committed_view_digest` 固定派生为 lowercase hex `sha256` of UTF-8 concatenation `fiber_id + ":" + episode_id + ":w4-spike-initial-view"`（SQL 内用 `sha256`/`encode` 确定性实现）；初始 `episode_version=1`。
3. `w4ep_change_target(p_fiber_id text,p_expected_target_version bigint,p_new_target_digest text,p_prewrite_delay_ms integer)`：authority → root marker → fiber `FOR UPDATE` → 锁后重读 target_version；写入 target/version + progress + receipt，其中新 `target_version=p_expected_target_version+1`。返回必须含 `observed_target_version`（写入后新值）与决策事实。
4. `w4ep_transition_unloading(p_fiber_id text,p_episode_id text,p_prewrite_delay_ms integer)`：authority → root marker → episode `FOR UPDATE` → 仅锁后 `Active AND NOT inverse_intake_sealed AND outcome IS NULL` 允许；UPDATE 带源谓词并要求 row_count=1；否则 `INVALID_STATE_TRANSITION` 零 delta。
5. `w4ep_invoke_inverse_write(p_effects jsonb,p_prewrite_delay_ms integer)`：inverse-bearing InvokeRoot surrogate。不得取 authority。consumer episode `FOR SHARE` → root marker → 单快照 admission/seal check → 规范化全部 effect 并拒绝重复/缺失 target key → distinct target key lexicographic ascending 逐行 `FOR UPDATE` → 全部 key locks 后才按显式 `program_order` 逐项写 effect journal/target/inverse/receipt；`nextval` 只在 key locks 后的同一 program-order loop 中调用。不写 lifecycle progress。
6. `w4ep_process_intent_planned(p_execution_id text,p_attempt integer,p_fiber_id text,p_episode_id text,p_idempotency_key text,p_input_hash text,p_fencing_token bigint)`：consumer episode `FOR SHARE` → root marker → 单语句 admission snapshot；未 retiring/sealed 才 INSERT planned acquire intent；不写 progress/receipt。
7. `w4ep_compensation_intent_planned(p_execution_id text,p_attempt integer,p_fiber_id text,p_episode_id text,p_inverse_seq bigint,p_idempotency_key text,p_input_hash text,p_fencing_token bigint,p_descriptor_digest text)`：authority → root marker → episode `FOR UPDATE` → require Unloading → ensure seal → inverse row `FOR UPDATE` → descriptor target keys ascending → ownership/pending/input_hash/fence validation → 同事务 INSERT PLANNED。若本次需要新写 seal flag，则 seal UPDATE 与 validation 通过后的 PLANNED 必须属于同一原子写集；validation failure/`COMP_INTENT_REJECT` 必须零 delta，不得只提交 seal。exact same `(execution_id,attempt,input_hash)` adopt existing；不同 input_hash `IDENTITY_CONFLICT` 零 delta。
8. `w4ep_consume_inverse(p_fiber_id text,p_episode_id text,p_inverse_seq bigint,p_input_hash text,p_descriptor_digest text,p_force_local_error boolean,p_prewrite_delay_ms integer,p_postfailure_precommit_delay_ms integer)`：authority → root marker → episode `FOR UPDATE` → require locked Unloading → inverse_failed precedence → ensure seal → 在锁内按 `seq DESC` 物化 roster 并做 positional-prefix/duplicate/structure 检查 → exact retry/ordering/identity → inverse row `FOR UPDATE` → descriptor target keys ascending `FOR UPDATE` → 锁后 ownership compare → success atomic consumed+target restore+receipt+progress。请求 `input_hash`/descriptor identity mismatch 是 `IDENTITY_CONFLICT` 且零 delta；只有 target owner/version/observed_domain mismatch、target missing 或 deterministic ordinary local error 才写 `inverse_failed`+diagnostic receipt+no-advance progress，且不写 target。`p_force_local_error` 是 spike-local deterministic ordinary-error 控件，harness 只在 inverse-error case 使用。

`prewrite_delay_ms` 只能在该 entrypoint 的 mandatory locks 全部取得后、首个业务写入前 `pg_sleep`；`postfailure_precommit_delay_ms` 只能在 failure facts 已写、函数返回前延迟。二者不得改变写集或判定。

Root marker：合同首锁成功后、任何写入前调用 backend-scoped 双整数 advisory xact key 的 `pg_try_advisory_xact_lock(1463025665, pg_backend_pid())`。取锁前必须在 `pg_locks` 精确检查当前数据库、当前 PID、`classid=1463025665/objid=pg_backend_pid()/objsubid=2` 的 granted marker；已持有或取锁失败均返回 `INVALID_ROOT` 且零 delta。该 marker 只限制同一 backend 同一顶层事务的第二根，不得跨 backend 全局互斥。函数还需把 `session_user`/`current_user`/隔离级写入返回 JSON 的 `role_evidence`。

返回 JSON 共通键冻结：`outcome`、`role_evidence`、`write_summary`、`receipt_id`、`diagnostic`；适用时还必须含 `observed_target_version`、`observed_episode_version`、`observed_prefix`、`position`、`inverse_seq`、`settlement_receipt_id`、`seal`。`seal` 至少含 `already_sealed`、`sealed_in_this_tx`、`acquire_scan_count`、`compensation_scan_count`、`blocking_acquire_ids`、`blocking_compensation_ids`。seal scan 不得短路，active acquisition 与 compensation blocker ID 都要记录。

## 4. `w4ep_invoke_inverse_write` JSON 输入

`p_effects` 必须是 JSON array，所有元素同一 `(fiber_id,episode_id)`。每项字段：

```json
{
  "fiber_id":"f",
  "episode_id":"e",
  "effect_id":"effect-1",
  "effect_version":1,
  "target_key":"target-a",
  "observed_domain":"domain-a",
  "input_hash":"sha256:...",
  "descriptor_digest":"sha256:...",
  "descriptor_version":1,
  "before_owner_effect_id":"none",
  "before_owner_effect_version":0,
  "before_state":{"value":"before"},
  "after_state":{"value":"after"},
  "program_order":1,
  "inverse_kind":"restore_before_state"
}
```

target 不存在时，forward writer 可在锁后按 before-owner triple 插入且 `target_version=before_owner_effect_version+1`；存在时按 identity compare 后更新为 after-state且 `target_version=old_target_version+1`。effect/inverse/receipt 同事务；rollback 不留任何业务行。sequence 空洞只记 `nontransactional_sequence_effects`。

## 5. Selector/consumer 返回 outcome 闭集

至少使用计划冻结字符串：`CONSUMED`、`EXACT_RETRY_ADOPTED`、`DEFER_UNTIL_SEALED`、`BLOCKED_INVERSE_FAILED`、`CORRUPT_STOP`、`IDENTITY_CONFLICT`、`OUT_OF_ORDER_REJECT`、`BLOCKED_COMPENSATION_DEBT`、`EMPTY_LEDGER_CLOSE_ELIGIBLE`、`LEDGER_EXHAUSTED_CLOSE_ELIGIBLE`、`INVALID_STATE_TRANSITION`、`INVALID_ROOT`、`COMP_INTENT_REJECT`、`POST_SEAL_REJECT`。实现可补充 `ERROR`/`INVALID_INPUT`，但不得把计划要求的 outcome 改名。

## 6. Fixture/probe 签名

fixture/corruption injector 签名以协调者 manifest 为准，全部 SECURITY DEFINER、只授 `w4_fixture`：

- `w4fx_write_inverse_row` / `w4fx_update_inverse_status`：直接构造 pending/consumed/inverse_failed/compensated_unknown、前缀缺口、重复 identity 等腐败形状。fixture function 闭集就是协调者 manifest `fixture_signatures` 的键；scanner 不得把新增未登记 `w4fx_*` 当授权。
- `w4fx_write_effect_target` / `w4fx_delete_effect_target`：构造 owner/domain/version mismatch、missing target。
- `w4fx_write_acquire_intent` / `w4fx_write_compensation_intent`：构造 planned/claimed/dispatched/unknown/settled/not_sent scan fixture。
- `w4fx_write_progress_row` / `w4fx_write_receipt_row`：构造 duplicate consumed settlement evidence。
- `w4probe_lock_row(p_row_kind text,p_fiber_id text,p_episode_id text,p_seq bigint,p_target_key text,p_lock_mode text)`：fixture 连接在显式事务内调用并保持打开；`row_kind ∈ authority|fiber|episode|inverse|target`，`lock_mode ∈ share|update`。函数只锁行不写业务行。

## 7. Harness 调用约定

- Python 一律 `uv run --frozen`；不联网；不改 `v26/w2/**`、`v26/w3/**`、`v26/contracts/**`、`v26/designs/**`、根 `pyproject.toml`/`uv.lock`。
- 只用 scratch copied PostgreSQL 18.4 和 copied libpq；角色连接用 Unix socket、private scratch cluster。
- 所有 runtime case 必须显式 `BEGIN`/COMMIT/ROLLBACK 由 harness 控制；写入 evidence 前所有登记连接 `PQTRANS_IDLE`。
- `prewrite_delay_ms` 建议 150–400ms；observer 采样不得依赖 wall-clock 猜测，需 barrier + `pg_blocking_pids` + tuple/xact 坐标或 controlled single-row attribution。
