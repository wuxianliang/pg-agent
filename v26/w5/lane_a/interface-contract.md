# v26 W5 Lane A interface contract (A1+A2, scratch-only)

Status: **spike-only interface for Lane B/Lane C coordination**.  This is not production schema/API evidence, not a production role/GRANT/RLS model, not proof of real external conditional execution, and not the W5 authoritative gate.  Implementation artifacts are confined to `v26/w5/sql/**` and `v26/w5/lane_a/**`.

## 1. Scratch runtime assumptions

- PostgreSQL: copied locked PostgreSQL **18.4** installation from `v26/toolchain-lock.toml`; every run copies the installation into private temporary storage.
- Transport: private Unix socket only (`listen_addresses=''`); no TCP listener, no network, no real provider.
- Database: fresh disposable `postgres` database; SQL loader is intentionally **non-idempotent**.
- Runtime transactions are caller-controlled.  SQL entrypoints do not issue `COMMIT`; Python helpers wrap exactly one logical entrypoint in `BEGIN`/`COMMIT` or `ROLLBACK`.
- Runtime write entrypoints require `session_user='w5_owner'` and `transaction_isolation='read committed'`; otherwise they return `INVALID_ROOT`.
- The advisory transaction-root marker is only a scratch duplicate-entrypoint guard.
- Narrow tests print `NON_AUTHORITATIVE_NARROW_TEST`; they write no authoritative evidence/handoff and do not claim gate pass.

## 2. SQL load order and roles

Load as scratch superuser:

```bash
psql -XAtq -v ON_ERROR_STOP=1 -f v26/w5/sql/000_load.sql
```

Order:

1. `001_roles.sql`
2. `010_schema.sql`
3. `020_fixture_control.sql`
4. `030_retirement.sql`
5. `035_compensation.sql`
6. `040_readface.sql`
7. `050_grants.sql`

Roles:

| Role | Intended use | Access shape |
|---|---|---|
| `w5_catalog_owner` | SQL installation owner | owns objects; not a runtime test role |
| `w5_owner` | scratch authority write root | EXECUTE on `w5ep_*` and `w5cs_*`; no direct base-table DML grant |
| `w5_fixture` | fixture injection only | EXECUTE on closed `w5fx_*`; all fixture writes are `fixture_injected` |
| `w5_ordinary` | ordinary read/admission face | EXECUTE only on `w5read_*`/`w5ordinary_admission`; SELECT only on `w5public.episode_status` |
| `w5_auditor` | positive-control observer | SELECT on `w5spike` tables and approved public status; no write entrypoints |

## 3. Canonical inverse identity and target domain

Python helper conventions in `control.py`:

- `input_hash = sha256_utf8(f"{fiber}|{episode}|{seq}|{effect_id}|{effect_version}")`.
- `descriptor_digest = sha256_utf8(canonical_json({"effect": effect_id, "version": effect_version, "domain": ordered_keys}))`.
- Target keys match `^[A-Za-z0-9_.:/-]+$`, are deduplicated, and sorted ascending.
- `observed_domain_digest` is SHA-256 of compact JSON array text of sorted keys.

These are scratch helper formulas.  SQL compares stored and caller-presented hashes exactly; it does not infer production digest semantics.

`inverse_ledger.inverse_kind` is one of:

- `pg_native_restore` — consumed only by PG-native `RetirementTx` compensation-boundary logic.
- `external_fake` — provider/process/external spike inverse; consumed only through CompensationSpan settle.  `w5ep_consume_inverse` rejects a pending external inverse with `INVERSE_KIND_MISMATCH_REJECTED` instead of interpreting it as PG-native SQL.

## 4. PG-native retirement entrypoints (A1)

### `w5spike.w5ep_consume_inverse`

```sql
w5spike.w5ep_consume_inverse(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_input_hash text,
  p_descriptor_digest text,
  p_force_inverse_error boolean,
  p_cancel_delay_ms integer
) RETURNS jsonb
```

`p_force_inverse_error`/`p_cancel_delay_ms` are scratch fault-injection controls only.

Core outcomes include `INVERSE_CONSUMED`, `ADOPT_PRIOR_SETTLEMENT`, `BLOCKED_INVERSE_FAILED`, `IDENTITY_MISMATCH_REJECTED`, `INVERSE_KIND_MISMATCH_REJECTED`, `INVERSE_FAILED_COMMITTED`, `CORRUPT_STOP`, `BLOCKED_COMPENSATION_DEBT`, `READY_FOR_FINAL_CLOSE`, `INVERSE_NOT_FOUND`, `DEFER_UNTIL_SEALED`, `LIFECYCLE_GUARD_BLOCKED`, `INVALID_INPUT`, and `INVALID_ROOT`.

Lock order is authority row → episode row → inverse row → observed-domain target keys ascending.  First inverse intake does the seal-or-defer scan under authority+episode locks.  Positive PG-native success writes compensation target rows, consumed marker, receipt, and progress in one outer transaction.  Ownership failure never opens the compensation boundary.  Ordinary inverse error rolls back the inner compensation boundary and commits outer `inverse_failed`/no-advance facts.  Cancel/FATAL outside the narrowed ordinary-error path aborts the entire caller transaction.

### `w5spike.w5ep_final_close`

```sql
w5spike.w5ep_final_close(p_fiber_id text, p_episode_id text) RETURNS jsonb
```

Independent LifecycleTx.  It locks/rereads episode, inverse rows, target rows, debt rows, and relied pin rows before deciding.  Outcomes: `CLOSE_COMMITTED`, `CLOSE_BLOCKED`, `ADOPT_FINAL_CLOSE`, `DEFER_UNTIL_SEALED`, `INVALID_INPUT`, `INVALID_ROOT`.

## 5. CompensationSpan SQL/control chain (A2)

### 5.1 Span row identity/state

`w5spike.compensation_intent` is the minimal span carrier:

- inverse identity: `fiber_id`, `episode_id`, `inverse_seq`
- execution identity: `execution_id`, `attempt`, `idempotency_key`, `input_hash`, `fencing_token`
- condition/dispatch evidence: `external_condition_id`, `condition_digest`, `outbound_digest`, `evidence_ref`
- state: `compensation_status` in `planned`, `claimed`, `dispatched`, `unknown`, `settled`, `failed`, `not_sent`

The primary key is `(execution_id, attempt)`.  W5 does not implement owner repair/new-attempt policy.  After a conflict, failure, or unknown outcome, Lane A does **not** automatically create another attempt.

`w5spike.episode.current_fencing_token` is the scratch fence fact reread under locks.  `w5fx_set_episode_fence` is fixture-only advancement for adversarial tests.

### 5.2 `CompensationIntentTx`

```sql
w5spike.w5cs_create_intent(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_idempotency_key text,
  p_input_hash text,
  p_descriptor_digest text,
  p_fencing_token bigint,
  p_external_condition_id text
) RETURNS jsonb
```

Behavior:

1. locks authority then episode;
2. requires an open `Unloading` episode;
3. if not yet sealed, performs the same active acquisition/compensation scan as first `RetirementTx`; active rows produce `DEFER_UNTIL_SEALED`, clean scan writes `inverse_intake_sealed=true`;
4. locks the inverse row;
5. requires `inverse_kind='external_fake'`, `status='pending'`, matching input/descriptor digest, and current fence;
6. locks stable target keys ascending and validates owner/version/domain digest;
7. same full existing `(execution_id,attempt,idempotency_key,input_hash,fencing_token)` returns `ADOPT_EXISTING_INTENT`;
8. mismatched identity or any pre-existing attempt for the inverse returns a blocked/conflict outcome, never a concurrent second `PLANNED`;
9. success inserts one `planned` row and one `intent_planned` control event.

Primary outcomes: `INTENT_PLANNED`, `ADOPT_EXISTING_INTENT`, `INTENT_CONFLICT_BLOCKED`, `IDENTITY_MISMATCH_REJECTED`, `STALE_FENCE_BLOCKED`, `INVERSE_KIND_MISMATCH_REJECTED`, `INVERSE_NOT_PENDING_BLOCKED`, `OWNERSHIP_REVALIDATION_BLOCKED`, `DEFER_UNTIL_SEALED`, `LIFECYCLE_GUARD_BLOCKED`, `INVALID_INPUT`, `INVALID_ROOT`.

Important result keys for Lane C: `execution_identity`, `intent_status`, `condition_digest`, `external_condition_id`, `evidence_ref`, `ownership.target_digest`, `ownership.target_key_order`, `ownership.lock_order`, `seal_write`, `scan_rows`, `new_execution_attempt_count`, `control_tx_boundaries`, `lock_order`, `zero_write_delta`.

### 5.3 `CompensationControlTx`

```sql
w5spike.w5cs_control_transition(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint,
  p_transition text  -- 'claim' or 'dispatch'
) RETURNS jsonb
```

Each invocation is one independent short control transaction.  There is no external IO inside SQL.

- `claim`: `planned → claimed`
- `dispatch`: `claimed → dispatched`, writes `outbound_digest` plus a control receipt/event

Before transition it locks/rereads authority, episode, inverse, original intent, and target rows; it requires pending inverse, exact input/idempotency identity, current fence, expected state, and unchanged ownership/condition digest.  Failure returns `CONTROL_REVALIDATION_BLOCKED` with `transition_count_delta=0` and `new_dispatch_count=0`.

Lane B rule: a fake executor may be invoked only **after** the dispatch transaction has committed and a committed `dispatched` row/outbound digest exists.  `dispatch_committed_before_fake_invocation` in the result means the SQL control transaction is the boundary that must be committed before Lane B invocation; SQL itself cannot invoke or prove the external stub received anything.

### 5.4 Fake executor receipt schema expected by settle

Lane B fake executor receipts must be JSONB objects with exactly these semantic fields (additional script metadata may be present but is not authoritative to Lane A):

```json
{
  "schema": "w5-fake-executor-receipt-v1",
  "receipt_id": "unique-script-receipt-id",
  "inverse_identity": {"fiber_id": "F", "episode_id": "E", "seq": 1},
  "execution_identity": {
    "execution_id": "exec-1",
    "attempt": 1,
    "idempotency_key": "idem-1",
    "input_hash": "64 lowercase hex chars in Lane A tests",
    "fencing_token": 1
  },
  "condition_digest": "value returned by w5cs_create_intent",
  "external_condition_id": "same condition id used at intent creation",
  "scripted_outcome": "conditional_success | conditional_rejected | explicit_failure | unknown | stale_fence_rejected",
  "fake_invocation_index": 1,
  "no_new_effect_log_position": 1,
  "evidence_origin": "fake_executor_spike"
}
```

`condition_digest` is scratch-local SQL digest material.  Lane B must reuse the digest returned by intent creation/dispatch rather than reimplementing SQL `jsonb` encoding.

A malformed shape returns `RECEIPT_SCHEMA_REJECTED`; shape-valid but identity/condition-mismatched evidence returns `RECEIPT_IDENTITY_REJECTED` with zero peer-evidence write.

### 5.5 `CompensationSettleTx`

```sql
w5spike.w5cs_settle(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint,
  p_receipt jsonb
) RETURNS jsonb
```

Behavior under authority/episode/inverse/intent/target locks:

- revalidates pending inverse, exact execution/input identity, current fence, ownership snapshot, and condition digest;
- accepts only a schema-valid receipt bound to the original inverse/execution/attempt/idempotency/input/fence/condition;
- `conditional_success`: writes peer evidence, scratch local projection, inverse `consumed` settlement, and advance lifecycle progress atomically; intent becomes `settled`;
- `conditional_rejected`, `stale_fence_rejected`, or `explicit_failure`: no consumed marker and no target effect; writes peer evidence/audit facts, intent terminal `failed`, and unresolved `compensation_failed` debt;
- `unknown`: no consumed marker; writes peer evidence/audit facts, intent `unknown`, and unresolved `unknown` debt;
- failure/unknown therefore block suffix and final close.  There is no retry, skip, degrade, or automatic new attempt.

Outcomes include `SUCCESS_SETTLED`, `FAILURE_RECORDED_ZERO_NEW_EFFECT`, `UNKNOWN_DEBT_RECORDED`, `ADOPT_PRIOR_SETTLEMENT`, `RECEIPT_SCHEMA_REJECTED`, `RECEIPT_IDENTITY_REJECTED`, and `SETTLE_REVALIDATION_BLOCKED`.

Important Lane C keys: `atomic_triple.peer_evidence`, `atomic_triple.local_projection`, `atomic_triple.consumed_marker`, `atomic_triple.lifecycle_progress`, `atomic_triple.same_top_level_transaction`, `settle_revalidation`, `ownership.target_digest`, `send_counter_delta`, `new_execution_attempt_count`, `new_dispatch_count`, `external_invocation_delta`, `new_effect_count`, `debt_kind`, `peer_receipt_id`, `settle_receipt`.

Counter interpretation: SQL control/settle/reconcile transactions never invoke the fake executor, so their transaction-local `send_counter_delta` and `external_invocation_delta` are zero.  They do **not** mean the already-dispatched original fake executor invocation never happened.  Lane B must separately emit its deterministic stub-side invocation/send counter and script position; Lane C must combine the committed control-boundary facts with those harness counters.

### 5.6 `ReconcileTx`

```sql
w5spike.w5cs_reconcile(
  p_fiber_id text,
  p_episode_id text,
  p_inverse_seq bigint,
  p_execution_id text,
  p_attempt integer,
  p_idempotency_key text,
  p_input_hash text,
  p_fencing_token bigint
) RETURNS jsonb
```

Reconcile binds only the original inverse/execution/attempt/idempotency/input/fence identity.

- If the original settlement is already committed (`inverse consumed` + intent `settled`), outcome is `ADOPT_PRIOR_SETTLEMENT` with `adopted_original_settlement=true`.  It writes only reconcile audit/receipt facts; it does not redispatch, duplicate peer evidence/projection/consumed rows, or consume a next inverse.  A direct retry of `w5cs_settle` is stricter: it adopts only after runtime identity/fence validation and byte-equivalent original fake-receipt comparison; wrong input identity or mutated receipt is rejected rather than adopted.
- If a dispatched span has no reliable settlement, it records/maintains unresolved `unknown` debt and returns `UNKNOWN_DEBT_MAINTAINED`.
- Otherwise it returns `RECONCILE_BLOCKED` while preserving existing debt/history.

Always expect `new_dispatch_count=0`, `control_transition_delta=0`, `external_invocation_delta=0`, `new_effect_count=0`, `next_seq_consumed=false`, `never_new_dispatch=true`.

## 6. Compensation audit/projection tables

Lane C may inspect these scratch tables directly as `w5_auditor`:

- `w5spike.compensation_intent` — span identity/state carrier.
- `w5spike.compensation_control_event` — committed control/audit events (`intent_planned`, `control_claimed`, `control_dispatched`, `settle_success`, `settle_failure`, `settle_unknown`, `reconcile_adopt`, `reconcile_blocked`).
- `w5spike.compensation_peer_evidence` — validated synthetic fake executor receipt evidence.
- `w5spike.compensation_local_projection` — scratch projection written only for original conditional-success settlement.
- `w5spike.compensation_debt` — unresolved `compensation_failed`/`unknown` debt.
- `w5spike.compensation_degraded_projection` — fixture-only degraded audit projection.  Rows are constrained to `degraded_kind='compensated_unknown'`, `projection_only=true`, `evidence_origin='fixture_injected'`.  Runtime never reads them to satisfy exact prefix, write consumed, clear debt, unblock suffix, or unblock close.  W5 does not implement owner repair/unlock.
- `w5spike.receipt_journal` / `w5spike.lifecycle_progress` — control/settle/reconcile receipts and no-advance/advance control facts.

Zero-new-dispatch/zero-new-effect whitelist interpretation for retry/reconcile/adversarial cases:

- forbidden: new `PLANNED` attempt, new claim/dispatch transition, new external invocation, new target effect, consumed next inverse, skipped inverse, silently resolved debt;
- allowed audit/control facts: original failure/unknown peer receipt evidence, unresolved debt row, terminal span state update, no-advance settlement progress, and reconcile audit/receipt rows;
- adoption of a committed original settlement is explicitly marked `adopted_original_settlement=true` and must not be counted as a new effect.

## 7. Fixture-control surface (`w5_fixture` only)

Exact writers:

```sql
w5spike.w5fx_seed_episode(text,text,text,boolean,boolean,text,bigint)
w5spike.w5fx_update_episode(text,text,text,boolean,boolean)
w5spike.w5fx_set_episode_fence(text,text,bigint)
w5spike.w5fx_write_target(text,text,bigint,jsonb,bigint)
w5spike.w5fx_update_target(text,text,bigint,jsonb,bigint)
w5spike.w5fx_delete_target(text)
w5spike.w5fx_write_inverse(text,text,bigint,text,bigint,text,text,jsonb,text,jsonb,text)
w5spike.w5fx_update_inverse_status(text,text,bigint,text,text,jsonb,text)
w5spike.w5fx_write_acquire_intent(text,integer,text,text,text,text,bigint,text,jsonb)
w5spike.w5fx_write_compensation_intent(text,integer,text,text,bigint,text,text,bigint,text,jsonb)
w5spike.w5fx_write_compensation_debt(text,text,bigint,text,text,jsonb)
w5spike.w5fx_write_degraded_projection(text,text,bigint,text,integer,jsonb)
w5spike.w5fx_write_pinc_rely(text,text,text,text,text,text,text,boolean,text,jsonb,text)
w5spike.w5fx_set_pinc_relied(text,boolean,text)
w5spike.w5fx_write_step_checkpoint(text,text,text,text,text)
```

The trailing argument of `w5fx_write_inverse` is `inverse_kind`; use `'external_fake'` for CompensationSpan cases and `'pg_native_restore'` for A1 PG-native cases.  Fixture writers are control-plane seeding only; they do not model runtime settlement.

## 8. Lane B expected inputs/drivers (not implemented by Lane A)

Lane B owns deterministic fake executor scripts and crash-input drivers.  Lane A only provides the SQL/control boundary above.  Lane B should supply at least:

1. pre-dispatch crash input: no fake invocation/send before committed `dispatched`; resume uses the same execution/attempt identity;
2. post-dispatch/pre-receipt crash input: reconcile original identity; no second dispatch;
3. settle-response-lost input: same identity reconcile/adopt; no duplicate projection/consumed effect;
4. conditional-success script: schema-valid receipt bound to intent-returned condition digest;
5. conditional-rejected/stale-fence/explicit-failure/unknown scripts: no consumed rewrite, correct debt/failure audit, zero new dispatch/effect.

Lane B must emit its own fake invocation index, send counter, no-new-effect log position, script identifier, and crash-window label.  Lane A's `synthetic_fake_receipt` helper is only a narrow control-test convenience and is not a Lane B executor driver.

## 9. Ordinary read/admission/forward-write face

Read/admission entrypoints:

```sql
w5spike.w5read_episode_status(text,text)
w5spike.w5read_ordinary_target(text,text,text)
w5spike.w5read_teardown_safe_pin(text)
w5spike.w5ordinary_admission(text,text,text,text,text,text,text,boolean,text,text,text,text)
```

Additive minimal forward-write surrogate for W5-03 physical binding:

```sql
w5spike.w5ordinary_forward_write(
  p_snapshot_id text,
  p_consumer_fiber text,
  p_consumer_episode text,
  p_target_key text,
  p_provider_fiber text,
  p_provider_episode text,
  p_contract_digest text,
  p_caller_target_equals_committed_view boolean,
  p_caller_omega_digest text,
  p_captured_pin_id text,
  p_captured_pin_digest text,
  p_op_class text,
  p_forward_effect_id text,
  p_forward_effect_version bigint,
  p_forward_payload jsonb,
  p_inverse_input_hash text,
  p_inverse_descriptor_digest text,
  p_observed_domain_digest text
) RETURNS jsonb
```

This entrypoint is executable only by `w5_ordinary`.  It is a scratch-only single-key surrogate for MISS-12/13 holder atomicity and post-seal no-append probes; it is **not** production forward runtime semantics, production admission, PinC, CAD, or multi-key/general write pipeline behavior.

Behavior contract:

- one statement-level snapshot joins provider lifecycle, `retire_requested`, `inverse_intake_sealed`, optional bound pin facts, contract/op class inputs, caller equality/omega inputs, and target presence/payload facts; the provider episode row is locked `FOR SHARE` for the caller transaction;
- admission succeeds only for `Active`, not retire-requested, not sealed, caller target equality true, and absent-or-valid captured pin under the existing scratch admission rule; retire gap, Unloading/Closed/absent, drift, and invalid pin reject closed;
- after admission, the single canonical target key is serialized with a scratch transaction-scoped advisory key lock and any existing row is locked `FOR UPDATE`; target facts are revalidated against the admission snapshot before allocation/write;
- sequence allocation occurs only after those locks; admit writes exactly one pending `inverse_ledger` row and one `effect_target` insert/update in the same caller-controlled transaction;
- the SQL function never commits.  Holder `COMMIT` lands inverse+effect+admission audit together; holder `ROLLBACK` removes all three.  Lane C must treat this as scratch evidence of atomic holder behavior, not production forward-write proof;
- `restore_state` binds prior target presence, owner/version, target version, and payload.  `prior_present=true` (or the legacy A1 absence of that field) restores by UPDATE; explicit `prior_present=false` requires all prior row facts to be JSON null and, only after exact forward ownership is confirmed, restores by DELETE of that single target row.  This is additive scratch restore-descriptor support, not production insert/delete inverse semantics.  Python helper `forward_inverse_identity` supplies deterministic scratch input/descriptor/observed-domain digests; SQL validates the observed-domain digest against the one canonical key;
- sealed/post-seal providers reject and never append forward inverse/effect rows;
- rejection returns `forward_inverse_rows=0` and `effect_rows=0`.  Admission audit rows may exist and are not counted as forward writes.

Important result keys for Lane C: `snapshot_fields`, `reject_receipt`, `admit_receipt`, `forward_inverse_rows`, `effect_rows`, `write_delta`, `zero_write_delta` (object only for reject; boolean false on admit), `seq`, `target_key`, `lock_facts.episode_lock_mode`, `lock_facts.episode_lock_scope`, `lock_facts.statement_level_snapshot`, `lock_facts.canonical_target_locks`, `lock_facts.seq_allocation_after_locks`, `post_seal_no_append`, `scratch_surrogate`, `not_production_forward_runtime`.

Python helper `ordinary_forward_write` deliberately does **not** BEGIN/COMMIT; callers/tests control holder transactions.  `forward_inverse_identity` is only a scratch digest convenience.

Ordinary users still cannot SELECT/INSERT base tables or execute owner write entrypoints.  Approved projection does not expose inverse positions/counts, target payload, debt diagnostics, progress counters, or receipt chains.  CompensationSpan internals remain auditor-only scratch rows.

## 10. Python control API

Module: `v26.w5.lane_a.control`.

Important wrappers:

- `W5Scratch(prefix=...)`
- `consume_inverse_tx(...)`
- `final_close_tx(...)`
- `create_compensation_intent_tx(...)`
- `compensation_control_tx(..., transition='claim'|'dispatch')`
- `settle_compensation_tx(..., receipt=...)`
- `reconcile_compensation_tx(...)`
- fixture helpers including `set_episode_fence` and `write_degraded_projection`

Each `*_tx` wrapper performs one explicit caller-controlled transaction and returns `{result, query_error, commit_ok, ...}`.  On SQL error it rolls back rather than fabricating a success/adoption fact.

## 11. Lane A narrow tests

Current scripts:

- `test_stale_inverse.py`
- `test_ownership_failures.py`
- `test_positive_and_retry.py`
- `test_inverse_error_and_failed_resume.py`
- `test_outer_abort_and_corrupt.py`
- `test_seal_close_readface.py`
- `test_debt_blocks.py`
- `test_compensation_control.py`
- `test_forward_write_admission.py`

`test_compensation_control.py` covers Lane A control-plane semantics with synthetic receipts.  It does not replace the Lane B fake-executor/crash narrow tests required by the W5 plan.  `test_forward_write_admission.py` covers only the single-key scratch forward-write holder binding; it is not a W5-03 concurrency driver or gate probe.

## 12. Still outside Lane A / not established by this spike slice

- Real provider/process/network execution, real peer conditional semantics, production fencing/lease behavior.
- Lane B deterministic fake executor scripts/crash-input drivers and their authoritative narrow evidence.
- Lane C comparator/gate/evidence matrix/handoff and `v26/w5/run_checks.py` integration.
- Owner-authorized repair/unlock/new-attempt policy for `compensated_unknown` or failed spans.
- Production schema, production roles/GRANT/RLS, production PinC/CAD/AdmissionState/StepCheckpoint control plane.
- Multi-authority/multi-fiber/generalist external inverse semantics.
