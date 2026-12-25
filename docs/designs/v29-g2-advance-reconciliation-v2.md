# V29 G2 advance reconciliation v2

- Date: 2026-12-25
- Scope: M7 only
- Implementation HEAD: `3c22441387243416fad907fafe5a45c97d8ef6b7`
- Vector: [`g2-core-matrices-v2.json`](../../v29/tests/vectors/g2-core-matrices-v2.json)
- Gate: [`test_g2_core_matrices.py`](../../v29/tests/test_g2_core_matrices.py)
- Status: **M7 evidence implemented; live result recorded in the M7 review. Three coeffect tamper rows are INCOMPLETE because the public Command error union cannot carry the SQL `pin_drift` detail key.**

This document is the M7 contract reconciliation required by the deep plan §7. It does not reopen D-G2-17, change frozen SQL, widen GRANT/RLS, add a second reducer, or claim M8/integrated closure.

## 1. Authority and fixed matrix

The behavioral authority is the composed g2 chain `1,2,3,4,5,7`, especially:

- `v29/cordis/schema_v2.sql` — composed step 7 and the effective `advance(uuid,bytea)` body;
- `v29/cordis/schema_v2_adaptations.sql` — the 22 hand-written replacements plus the declared G1 `debt_resolve` stub replacement;
- `v29/runtime/schema_v1.sql` — reviewed G4 session/barrier source; the real writer is not installed by the g2 chain, so the g2 matrix classifies that entry as structurally absent and the G4 live regression remains separate protective evidence;
- `v29/cordis/sql_command_port.py` — the production Command adapter and pre-commit reply validator;
- `v29/cordis/{dispose_scanner,dispose_driver,lifecycle_scanner,lifecycle_driver,upgrade_switch}.py` — production scanner/driver paths;
- `v29/runtime/{cordis_sql_driver,settlement_projection,sql_session_port,worker}.py` and `v29/exec/{ledger,native,accept}.py` — reviewed DB-contact paths.

The reviewed manifest fixes:

| Matrix | Fixed count | Oracle |
|---|---:|---|
| Command state/role cells | 87 | ordered full snapshot, exact receipt/payload/response bytes, effect identity, replay/conflict zero-write |
| Coeffect cells | 12 | frozen pin row identity, provider fiber/episode/epoch/contract/descriptor, claim-time revalidation, replay zero-write |
| Bypass cells | 3,630 | 10 roles × 33 live relations × 11 entry classes; live ACL/SQLSTATE for direct DML, SQL transitive closure for structural cells |
| D-G2-18 replacements | 23 | review count only; not counted as live cases |

The bypass relation set is the live `v29_cordis`/`v29_exec` catalog union, including events, allocator, requests, debts, pins, readiness and session bindings. A new relation, function, DB-contact Python file, or replacement changes the static gate failure instead of silently expanding coverage.

## 2. D-G2-10 — `advance` replay contract reconciliation

### 2.1 Effective ABI and identity

The historical draft's single-argument `advance(request_canonical bytea)` signature is superseded by the implemented and migration-bound ABI:

```sql
v29_cordis.advance(p_effect_id uuid, p_request bytea) RETURNS bytea
```

The authenticated principal is `principal_id(session_user)`. Command identity is `(principal, request_key)`; the effect ID is the deterministic SHA-256-derived UUID over principal, request key and verb. The payload's `canonical_bytes` is recomputed and compared byte-for-byte with canonical payload JSON before admission.

### 2.2 Exact committed install replay

For an identical committed `command_install` receipt, SQL returns canonical bytes derived from the stored `requests.response_envelope` with **only** `disposition` projected to `replay`:

```text
stored response || {"disposition":"replay"}
```

The stored response is not rewritten. Replay performs no second admission, insert, event allocation, allocator increment, or receipt mutation. The M7 command cells independently compare the complete snapshot before and after replay and re-read the stored response to prove it remains `committed`.

### 2.3 Other commands, conflicts and effect IDs

- Identical `command_reconcile` / `command_dispose` receipts return the stored canonical response bytes unchanged; a consumed reconcile continuation therefore remains `committed`, not `replay`.
- Same principal/key with changed payload bytes or changed verb returns `request_conflict` before a second write.
- A supplied effect ID that does not match the deterministic identity returns `effect_id_conflict`.
- Reserved `cordis/reconcile/<parent>/<ordinal>` continuations additionally revalidate parent/actor/ordinal/payload/current binding. Foreign, absent, forged and stale cases are separate manifest cells.

### 2.4 Closed error-union gap found by M7

The SQL `branch_error` helper can emit:

```json
{"reason":"pin_drift","key":"<service-key>"}
```

for `receipt_conflict`. `SqlCommandPort.validate_command_response` currently accepts only `{}` or `{"reason": string}`. Consequently the three coeffect `TAMPER-OOB` rows observe:

1. direct frozen SQL: canonical `receipt_conflict` / `pin_drift` with the key, full-snapshot zero-write;
2. production `SqlCommandPort`: fail-closed `PortError("invalid_reply")`, transaction rollback, full-snapshot zero-write.

The SQL behavior is safe, but the public Command contract cannot transport this real branch. M7 marks `CO-PATH-TAMPER-OOB`, `CO-CAPABILITY-TAMPER-OOB`, and `CO-BUDGET-TAMPER-OOB` **INCOMPLETE**. The follow-up must version the error-detail union or narrow the SQL detail without losing the key, then add M2/M7 regressions. M7 does not weaken the validator or relabel the rows as pass.

## 3. PIN-COEFFECT — 12 fixed lanes

For each of `path`, `capability`, and `budget`, the manifest freezes four vectors:

| Vector | Required evidence |
|---|---|
| `ORIGINAL` | real provider install/activation, consumer pin creation, production continuation claim-time revalidation, exact frozen pin readback |
| `WITHDRAW-REPLACEMENT` | provider withdrawal; replacement cannot steal the still-pinned address; old pin row remains byte-identical; consumer continuation takes the controlled divert path |
| `TAMPER-OOB` | fixture-only descriptor tamper; SQL canonical rejection and zero-write; public port fail-closed evidence; INCOMPLETE for the error-union gap |
| `EXACT-REPLAY` | exact stored bytes and complete zero-write snapshot on replay |

The frozen tuple is: slot full key, contribution ID, provider fiber/episode/epoch, contract digest, and frozen descriptor. The descriptor's selected path/capability/budget value is consumed by the existing `check_policy_ok` authority during activation and revalidated through the frozen binding at claim time. The budget lane separately proves the frozen `budget.max_units=3` policy accepts the original and rejects a changed `4`; it does not claim that mutable remaining budget is frozen.

Dynamic or out-of-bound facts are not misreported as frozen: remaining run budget, run count, lease expiry, current slot visibility and trusted V25 permit remain dynamic/outside this G2 pin tuple.

## 4. CONCURRENCY-BYPASS — closed catalog matrix

### 4.1 Roles and relations

Roles are loader, runtime, operator, readonly, no-group, multi-group, Cordis executor, migration admin, exec owner and obligation service. Internal ownership is explicitly not business authorization.

Relations are all 33 live tables in `v29_cordis`/`v29_exec`. The gate compares the live catalog to the manifest and fails on additions/removals.

### 4.2 Entry classes

| Entry | Classification |
|---|---|
| direct INSERT/UPDATE/DELETE/TRUNCATE | live effective ACL and actual SQLSTATE; every statement rolls back and full snapshot is unchanged |
| trigger/private helper | private invoker helper; business roles lack EXECUTE; trigger functions are not callable writers |
| `advance` | 12-relation SQL transitive write closure; loader/runtime ACL; operator logical allow does not grant EXECUTE |
| `advance_v2` | absent from g2 catalog; live `42883`; GC-08 projection is not counted as an installed g2 writer |
| legacy stub | callable compatibility surface fails closed before write; callability is not an operative grant |
| `debt_resolve` | operator-only SECURITY DEFINER exception; writes only debts/debt_resolutions |
| G4 session/barrier | the real G4 writer is absent from the g2 catalog; g2 contains only fail-closed G1 session stubs and no `barrier_stage`; the 8-relation source closure is reviewed separately and the G4 live regression is protective evidence |
| loader management/DDL | loader has no schema CREATE or direct management DML after D-G2-16; internal Cordis owner and migration admin have DDL ACL, which is explicitly not business authorization and is probed only with rollback |

Python DB-contact files are enumerated by AST under `v29/cordis`, `v29/runtime`, `v29/exec`, plus `v29/migrations.py`; the observed set must equal the reviewed set. SQL function call graphs and fixed DML statements provide the transitive relation closure. Dynamic SQL remains limited to the classified D-G2-17 sites and is not presented as full branch compilation proof.

## 5. D-G2-15 — allocator reconciliation

M7 finds exactly two inline allocator update sites in effective sources:

1. G2 `validate_and_apply_delta`: singleton `UPDATE ... RETURNING next_global_seq-1`, ROW_COUNT and total-row-count checks, then event insert in the same transaction;
2. G4 `barrier_stage(publish)`: singleton `UPDATE ... RETURNING next_global_seq-1`, then event insert in the same transaction.

Both use the same `v29_cordis.event_allocator` singleton. There is no second allocator and no sequence-object fallback. M7 live evidence covers rollback restoring allocator/events/receipts, commit consuming exactly one global sequence without a gap, and exact replay allocating nothing. The affected G4 terminal-barrier live regression is run separately as protective evidence.

Disposition: **accepted severity-C residual**. The duplication is retained; a future refactor may extract one helper but must not create a second authority or change G1 bytes. No ordering violation was found.

## 6. D-G2-18 — 23 replacement reconciliations

The table below records the real signature, origin, v29 delta, reachable caller, important branch and evidence boundary for every replacement. “Covered” means the current required Core behavior has live/static evidence; it does not claim every defensive branch was compiled or executed.

| # | Replacement / signature | Origin and v29 delta | Reachable caller / important branches | Evidence |
|---:|---|---|---|---|
| 1 | `role_family() text` | v24 permissions override; fixed v29 NOLOGIN/memberless/INHERIT role shape | `role_allowed`; owner/proowner/attributes/membership | role grid; bypass ACL |
| 2 | `advance(uuid,bytea) bytea` | v24 advance override; bytea ABI, identity, replay projection, G lock | all command/settlement paths; replay/conflict/reserved continuation | command matrix; M2 live |
| 3 | `install_payload_valid(jsonb) boolean` | v24 lifecycle override; artifact kind, policy/overlay, reuse shape | `install_preflight`, `install_admission`; new/reuse/invalid shape | install cells |
| 4 | `install_preflight(jsonb) jsonb` | v24 lifecycle override; reuse state/digest/root/owner checks | `advance`; reuse missing/digest/state/root/fiber/scope/owner | reuse cells |
| 5 | `install_delta(jsonb) jsonb` | v24 lifecycle override; root/child/existing/reuse deltas and v29 digests | `interpret_install`; four install forms | install full snapshots |
| 6 | `validate_delta(jsonb,text,boolean,text) jsonb` | v24 advance override; v29 op/event/successor vocabulary | `validate_and_apply_delta`; closed keys/cardinality/identity | all positive snapshots |
| 7 | `validate_install_domain(jsonb,jsonb,jsonb) jsonb` | v24 lifecycle override; reuse fiber-only and install postconditions | `validate_domain`; scope/install/fiber/ledger/event counts | install cells |
| 8 | `target_refs(text,uuid) jsonb` | v24 advance override; v29 typed PK/FK map, classified dynamic SQL | `discover_closure`, domain validators; eight targets/terminal effects | D-G2-17 boundary; closure audit |
| 9 | `lock_closure(jsonb) boolean` | v24 advance override; deterministic typed row locks, classified dynamic SQL | `advance`; missing target/ordered lock set | live command paths |
| 10 | `delta_write_closure_ok(jsonb,jsonb) boolean` | v24 teardown override; v29 write refs, classified dynamic SQL | `validate_domain`; fiber/episode/contribution/pin refs | full snapshots |
| 11 | `validate_and_apply_delta(uuid,uuid,jsonb,jsonb,jsonb,text) jsonb` | v24 advance override; single writer, v29 columns/digests/allocator/debts/receipts | `advance`; domain/event/successor/postcondition | all live lanes; allocator |
| 12 | `assert_delta_applied(jsonb) void` | v24 teardown override; v29 postconditions per op | `validate_and_apply_delta`; all domain ops | positive snapshots |
| 13 | `closing_delta(uuid,jsonb) jsonb` | v24 teardown override; retire→ok and v29 close events | `interpret_reconcile`; retire/divert/error/withdraw | off/coeffect withdraw |
| 14 | `pin_readable(uuid) boolean` | v24 teardown override; frozen tuple/provider revalidation | `run_settle_facts`, `run_successor_binding`; release/epoch/descriptor drift | coeffect; P08 regression |
| 15 | `activation_consistent(uuid) jsonb` | v24 lifecycle override; iterator/view/pin/provider closure | `assert_delta_applied`, `interpret_reconcile`; phase/view/binding/pin drift | coeffect; activation |
| 16 | `dispatch_fold(jsonb,jsonb) jsonb` | v24 events override; v29 listener rows/mode fold | event plan/progress/delta/domain; five modes | M6 event regression |
| 17 | `activation_event_plan(uuid,uuid,text) jsonb` | v24 events override; v29 listener declarations | activation/interpret/validate; availability/order | M6; effect barrier |
| 18 | `event_delta(uuid,jsonb) jsonb` | v24 events override; dispatch/listener settlement deltas | `interpret_settlement`, event domain | M6 event regression |
| 19 | `validate_event_domain(uuid,uuid,jsonb,jsonb,jsonb) jsonb` | v24 events override; actor/provider/contract/event checks | `validate_and_apply_delta`; listener/dispatch identity | M6; closure audit |
| 20 | `event_payload_valid(text,jsonb) boolean` | v24 advance override; v29 event closed shapes | `validate_delta`; install/reuse/lifecycle/run kinds | command/coeffect events |
| 21 | `fiber_live_state(uuid,uuid) jsonb` | v24 teardown override; contribution/pin/run/effect liveness | activation/provider/reconcile; cycle/overflow/forgery/failure | coeffect; dispose barriers |
| 22 | `reconcile_branch(uuid,text,bigint) jsonb` | v24 teardown override; v29 on/off/retry/ensure/advance | ensure/interpret/seed/domain; all lifecycle states | reconcile/advance cells |
| 23 | `debt_resolve(bytea) bytea` | **replaces frozen G1 fail-closed stub; no v24 mechanical counterpart** | operator only; open/reconciling/resolved/accepted_unknown and replay | M6/M3 debt regressions |

Disposition: **open severity-C reconciliation acceptance**. The 23 replacements, signatures, callers and required Core branches are now explicit, but acceptance remains open until the public Command error-union gap in §2.4 is fixed. Unexercised defensive branches are bounded review debt; the product gap is not hidden by C.

## 7. D-G2-17 — remains closed

M7 does not change the body-checking or dynamic-SQL proof boundary. The composed step has no `SET LOCAL check_function_bodies=off`; the real residual PL/pgSQL SCC remains `ensure_branch` / `reconcile_branch`; the three classified dynamic-SQL sites remain:

- `contributions.prev_contribution_id`;
- `installs.policy_ref`;
- `installs.overlay`.

Ordinary live coverage is not presented as full-branch compilation proof. The registry, rewriter and composer protective regressions remain required.

## 8. Exit status and follow-up

M7's command and bypass matrices are implemented with real port/SQL/scanner paths and full snapshot oracles. The 12 coeffect lanes are materialized; nine pass and three are explicitly INCOMPLETE for the public error-union gap in §2.4. Therefore this document does **not** declare M7/Core closed. The exact live gate output, protective regressions, cleanup and commit are recorded in [`v29-g2-closure-m7.md`](../reviews/v29-g2-closure-m7.md).
