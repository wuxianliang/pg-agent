# V29 G2 Deviation Ledger

Status: **open**. G2 is not closed. The 2026-12-25 closure confirmation at HEAD `97b562a` is recorded in `docs/reviews/v29-g2-closure-confirmation-2026-12-25.md`: the eight-gate base acceptance passes, while G2-Core and integrated closure remain incomplete. This ledger starts with the deviations introduced or touched by G2 Stage 0 (registry unfreeze, 2026-12-18) and is expected to grow during the G2 gate.

Severity: **A** = blocks the G2 gate closing; **B** = blocks a specific later gate; **C** = accepted for the current stage and must be revisited.

## 1. Stage 0 deviations

| id | sev | deviation | why accepted now | closing condition |
|---|---|---|---|---|
| D-G2-01 | C | The version 7 step `0007_cordis_kernel` creates no catalog objects; it is a single `COMMENT ON SCHEMA v29_cordis` marker. | It proves the sparse registry end to end (ledger row, dependency edge, profile views, live apply, replay, cleanup) while leaving every G1 exact-inventory, function-surface, ACL, `search_path` and stub validator valid for the `1..5` prefix with **no exemption**. Real DDL without a reviewed method set would pre-empt G2 Stage 1. | Stage 1 contract note reviewed (EGM Stage 5–6); `schema_v2.sql` replaced with real additive DDL; `_validate_g2_additions` extended to assert the new objects; `v29-g2-conformance-matrix.md` §4 rows covered. |
| D-G2-02 | A | `accept --profile g2` emits **no receipt/coverage artifact**. | The G1 receipt (`v29-g1-receipt-v2/v3`) and coverage (`v29-g1-coverage-v2/v3`) validators are version- and partition-specific: `48` vectors, `5/8/35` partition, exactly five migration steps, `server_version_num == 180004`, `applied_versions == [1..5]`. Silently parameterizing them would weaken signed G1 evidence. A G2 receipt schema is a distinct contract with its own schema id, domain-separation prefix and validator. | A G2 receipt/coverage schema plus validators land with their own negative matrix; then `accept --profile g2` writes and validates them. |
| D-G2-03 | C | `_validate_g2_additions` asserts only ledger shape, reserved-hole absence, version-7 name/digest and dependency marking. It does not build a G2 object inventory. | There are no G2 objects yet to inventory (D-G2-01). The G1 inventory validator is deliberately **not** extended, so it cannot silently accept missing G2 objects. | Same change as D-G2-01. |
| D-G2-04 | C | **Write-boundary amendment.** Stage 0 modified `v29/migrations.py` and `v29/tests/test_contracts.py`, which `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §13.4 lists as G1-owned (G2's allowed `Modify` column was only `v29/cordis/migrations.py` and `v29/README.md`). | §13.4 combined with F1–F16 deadlocked the ladder: G2 required edits that G2 was not permitted to make. Stage 0 replaces the stage-permission model with module ownership plus the rule "the G1 profile stays byte-identical and green; later gates add new profiles". This is the unfreeze decision recorded in `docs/plans/v29-development-strategy-2026-12-18.md` §3.3. | §13.4 rewritten as a module-ownership table in the architecture document; until then this deviation is the record of authority for the touched files. |
| D-G2-05 | C | `_check_static()` now loads `profile="g1"` explicitly instead of the default `"current"` registry; the default registry now includes version 7. | The §8.1 static preflight is a G1 artifact and must not change shape when a later gate registers SQL. Before Stage 0 the two profiles happened to coincide, which is exactly the coupling that blocked G2. The G1 preflight output is unchanged: `executable_equivalence=pass steps=5 entries=682`, `policy=pass stubs=34`, byte-identical to the pre-change run. | Permanent. No further action; recorded so the behavioural equivalence is explicit. |
| D-G2-06 | C | G1 assertions in `v29/tests/test_contracts.py` that inspected the **default** registry now inspect the `g1` **profile** view (three call sites). | The intent of those assertions is "the signed G1 baseline is exactly `1..5`", not "no later gate may ever register SQL". Retargeting preserves the intent and the exact expected values (`(1,2,3,4,5)`, `G1_EXECUTABLE_SHA256_BY_VERSION`, five application-order entries). | Permanent. |
| D-G2-07 | C | `v29/environment_policy.py` (already present, previously untracked) is committed together with this milestone. | `v29/migrations.py` already imported it at the time of this milestone; leaving it untracked would make the committed tree unimportable. The module is a fail-closed child-process environment scrubber with no secrets and no I/O beyond `os.environ`. | Permanent. |

## 1a. B5.1 deviation closure (2026-12-18)

Three B4 deviations are closed by restoring the v24 persistence columns on the
v29 schema rather than by rewriting the ported code. All three were immutability
/ storage surfaces only — no state machine read them, which is why adding the
columns is the faithful port and dropping them would have been a redesign.

| closed id | previous deviation | closure | evidence |
|---|---|---|---|
| D-G2-11 | `contributions.prev_contribution_id` had no v29 column | `ALTER TABLE v29_cordis.contributions ADD COLUMN prev_contribution_id uuid` plus a self-referencing FK `contributions_prev_contribution_fk` | declared in `v29/cordis/schema_v2_adaptations.sql`; the composer emits it as a declared DDL delta and the manifest records it under `ddl_delta_columns` / `ddl_delta_constraints` |
| D-G2-12 | `installs.policy_ref` had no v29 column | `ADD COLUMN policy_ref text` + closed CHECK `(policy_ref IS NULL OR policy_ref = 'chat_tool')` | same DDL delta |
| D-G2-13 | `installs.overlay` had no v29 column | `ADD COLUMN overlay jsonb NOT NULL DEFAULT '{}'::jsonb` + `installs_overlay_object` CHECK | same DDL delta |

Mechanics that make this fail-closed:

- The composer only admits `ALTER TABLE v29_cordis.<t> ADD COLUMN|ADD CONSTRAINT`, `OWNER TO` and table-level `GRANT`/`REVOKE` in the declared delta section; any other executable residue still aborts the compose.
- The manifest records the declared columns and constraints; `_validate_g2_additions` asserts each one actually exists in the live catalog.
- The G1 baseline validator now excludes exactly those declared columns/constraints from its exact inventory and ACL comparisons, so the signed `1..5` shape is still compared unchanged for everything else.

Verification after closure: `g2_accept=pass applied=1,2,3,4,5,7`, `test_cordis_install.py` 185 cases, G1 `migration_accept=pass_green`, `vectors_pass=5`, `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`.

## 1b. B5.4-P park — pin forgery axes are not zero-write (2026-12-18)

Pair P's gate `v29/tests/test_cordis_pin.py` stops at **P06** (provider_epoch tamper) with

```
P06 provider_epoch tamper zero-write: persisted state changed in
['effects','episodes','event_allocator','events','fibers','requests']
```

What this means, precisely:

- The positive axes of B5.4-P (activation pin freeze, provider withdrawal, frozen teardown,
  receipt-based command replay) reached green before P06, so the pin machinery itself works.
- The **forgery axes** (P06 provider_epoch tamper, P09) do **not** produce a zero-write refusal.
  The ported kernel diverts the request into a branch that commits side effects instead of
  rejecting it.
- Pair P's own analysis: "genuine recovery and forgery rejection are currently
  indistinguishable to the branch planner." That is a kernel-semantics gap, not a test defect.

Consequence: the gate file was **not** integrated (a deliberately red test must not land), and
the criterion itself is now under question. Two ways forward, and the second is not a test fix:

| option | what changes | owner |
|---|---|---|
| A. Repair the kernel | make the tampered axes reach the `invalid_args`/`receipt_conflict`/`stale_claim` branch before any delta commit, so the refusal is genuinely zero-write | Pair K (sole SQL owner) |
| B. Re-decide the criterion | if divert-and-commit is the intended v24 semantic for these axes, the plan's P06/P09 zero-write requirement must be re-decided by the design owner, and the matrix row must say so | design owner, not an agent |

Status of B5.4 at this point: C accepted (493 cases), I accepted (405 cases), P parked on P06/P09,
E and D not yet executed (the RepoPrompt agent ceiling measured at **1 concurrent agent**: batches of
2 and of 5 both lost all but one session before any file was written).

## 1c. B5.4-E and B5.4-D park — three kernel defects to repair before those gates can run (2026-12-18)

Both gates parked on defects in the **ported kernel**, not in the tests. Neither test file was
integrated; a red gate must not land.

| id | defect | who found it | what it blocks |
|---|---|---|---|
| K-1 | `v29_cordis.settlement_seed` fails at runtime: `SELECT DISTINCT t,id FROM seed` no longer matches the seed shape after the v29 column rename (`SQL function "settlement_seed" statement 1`, raised from `advance` line ~137) | Pair E (and Pair D hit the same failure) | every settlement-dependent event case; the `execution/open` and `inverse/open` debt projections in the debt gate |
| K-2 | `v29_cordis.dispose_plan` reads `contribution_id`, `effect_id`, `episode_id`, `run_id` from `dispose_subtree`, whose actual result columns are `id, install_id, depth`. The inverse branch therefore never blocks dispose: a second dispose commits and emits a reconcile successor instead of `blocked_unknown / inverse` | Pair D | the §5.7 dispose boundary and the "no lost inverse" criterion |
| K-3 | the forgery axes (P06 provider_epoch tamper, P09) are **not zero-write**: the request diverts into a branch that commits side effects. Genuine recovery and forgery rejection are currently indistinguishable to the branch planner | Pair P | the pin-freeze forgery criterion; see §1b |

K-1 and K-2 are mechanical rewrite residuals (both are "the ported SQL still names a pre-rename
shape"). K-3 is a semantic gap: either the branch planner must reject before committing the
delta, or the criterion itself must be re-decided by the design owner.

Decision taken: repair K-1 and K-2 in the rewriter/adaptations (Pair K, sole SQL owner), then
re-run E and D; for K-3 the design question is recorded and left for the design owner rather
than being settled by an agent.

Accepted B5.4 state at this point: **C accepted (493 cases), I accepted (405 cases)**; P, E, D
parked on K-1/K-2/K-3; the RepoPrompt agent ceiling is **1 concurrent agent**.

## 1d. K-1 / K-2 / K-3 closed (2026-12-19)

The three kernel defects recorded in §1c are repaired, and the design-owner decision on K-3 is
implemented (option A: forgery must be zero-write).

| id | repair | evidence |
|---|---|---|
| K-1 | `settlement_seed` seed shape corrected for the v29 column names; a settlement path now reaches its terminal state | kernel gate grew 43 → 72 cases (`701cca2`) |
| K-2 | `dispose_plan` references corrected against `dispose_subtree`'s actual result columns; an unresolved unknown inverse now blocks dispose | `[evidence] K-2 dispose_blocked unresolved_inverse=blocked_unknown reason=inverse zero_write=true` (`701cca2`) |
| K-3 | the branch planner now rejects a tampered provider epoch / frozen descriptor before any delta commit, while legitimate recovery still commits | `[evidence] K-3 tamper_rejected axis=provider_epoch,frozen_descriptor code=receipt_conflict reason=pin_drift zero_write=true` and `[evidence] K-3 legitimate_recovery consistent_pin=true provider_withdrawn=true recovery_committed=true outcome=divert` (`7ab3b1e`); kernel gate 95 cases |

Regression after all three: `test_cordis_inverse.py` 405, `test_cordis_concurrency.py` 493,
`test_cordis_install.py` 185, `accept --profile g2` pass, G1 `migration_accept=pass_green`,
`vectors_pass=5`, `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`
unchanged.

B5.4 owed gates then went green: C 493, I 405, P 82, E 1162, D 125. The debt gate keeps explicit
`[park]` lines for axes with no G2 authority (see matrix §4e.1) instead of faking them.

## 1e. D-G2-16 audit result: the closure claim fails (2026-12-19)

`v29/tests/test_cordis_role_audit.py` (4,553 cases, 3 parks) audits the authorization surface
under the real 1,2,3,4,5,7 chain. The audit does **not** close D-G2-16; it produces the evidence
that the closure condition is not met.

| parked axis | measured fact | consequence |
|---|---|---|
| `strict loader negative INSERT` | a `v29_loader_admin` login **can** INSERT into `v29_cordis.installs` and `v29_cordis.compensation_policies` under the frozen matrix | the "no direct table write" claim is false for at least those two relations |
| `strict legacy-stub non-execution` | `v29_runtime` and `v29_operator` retain EXECUTE on the legacy G1 stubs; every stub is behaviourally fail-closed (`P0001`) but still executable | executable surface is broader than the declared allowlist |
| `trigger-guard enforcement` | **0 non-internal triggers are attached to `v29_cordis` relations**, while 7 `guard*` functions are defined | the v24 immutability and append-only guards are **not enforced at all** |

### Root cause of the trigger gap

The port pipeline (`tools/port_v24_cordis.py`) ports `CREATE FUNCTION` bodies only. The
`CREATE TRIGGER` statements in `v24/cordis/sql/30_triggers.sql` are top-level DDL, so they were
never carried across — and an earlier fix that stopped trigger DDL leaking into function bodies
removed the accidental remainder. The guard functions exist and are callable, but nothing invokes
them.

Verified independently of the agent: `SELECT count(*) FROM pg_trigger ... WHERE nspname='v29_cordis'
AND NOT tgisinternal` returns **0**, and `pg_proc` has **7** `guard%` functions.

### Status

- **D-G2-16 stays open.** Its closing condition ("full role matrix, trigger inventory and negative
  direct-write tests pass") is now partially measured and explicitly **fails** on all three axes.
- New deviation **D-G2-21 (severity A)**: the ported guard functions are not attached as triggers,
  so `installs`/`fibers`/`episodes`/`contributions`/`effects`/`pins`/`requests`/`scopes` immutability
  and `events` append-only behaviour are unenforced. Closing condition: the `CREATE TRIGGER`
  statements are ported through a declared composer section, a trigger-inventory assertion exists,
  and a negative case proves each guard actually fires.
- The audit gate is accepted because it reports the measured truth and parks the three axes; it is
  not evidence that the surface is closed.

## 1f. D-G2-21 investigation result: the guard port reaches a semantic conflict (2026-12-19)

The trigger-attachment gap was investigated to a concrete blocker rather than a guess.

**What was tried.** The 22 `CREATE TRIGGER` statements in `v24/cordis/sql/30_triggers.sql` were
ported verbatim, admitted through a new declared composer section
(`TRIGGER_ATTACHMENT_RE`, one statement per trigger, exact `ON v29_cordis.<table>` and
`EXECUTE FUNCTION v29_cordis.<guard>()` shape), and the mechanical rewriter gained branch-aware
`NEW.`/`OLD.` column mapping because the multi-table guards switch on `TG_TABLE_NAME`
(`GUARD_BRANCH_COLUMNS`, per-branch segment boundaries at `ELSIF`/`ELSE`/`END IF`, a dedicated
ELSE map for `guard_current_episode`, and `guard_failure` bound to `fibers`).

**What happened.** With the triggers actually attached, the accepted root path fails inside
`validate_and_apply_delta`:

```
psycopg2.errors.ObjectNotInPrerequisiteState: episode lifecycle cannot reopen or rewrite closing facts
```

That message comes from `episodes_immutable`. Its v24 predicate forbids changing `state` while
`OLD.state='closing'`, but the v29 close flow legitimately performs `closing → closed` in
`episode_complete_close`. The ported guard therefore contradicts the ported close path.

**Decision taken.** The attachment was reverted so the tree stays green
(`g2_accept=pass`, `g2_evidence=pass`), and D-G2-21 stays open with this exact blocker. Two ways
forward, and the second is not a porting fix:

| option | work | who decides |
|---|---|---|
| A. Adapt the guard | `episodes_immutable` must allow the exact `closing → closed` transition (state, outcome, iterator and `closed_at` in one statement) while still forbidding reopening a closed episode and rewriting closing facts. Every other guard is likely fine and should be re-tested independently | SQL owner |
| B. Re-decide the close path | if v24 closed episodes without changing `state` in that step, the v29 `episode_complete_close` is the deviation, and the close path must change instead | design owner |

**Evidence that the rest of the port is sound.** Nine `*_immutable` guards, the three append-only
guards on `events`, `requests_no_delete`, the scope-cycle, pin-epoch, contribution-release and
graph guards all attached without a complaint; only the episode immutability predicate conflicts.

## 1g. D-G2-21 — the guards are ported and the enablement blast radius is measured (2026-12-19)

Option A was implemented. The `episodes_immutable` predicate now admits exactly one completion —
`OLD.state='closing' AND NEW.state='closed'` with `OLD.closed_at IS NULL AND NEW.closed_at IS NOT
NULL` — while still forbidding a reopen, an outcome/iterator rewrite during closing, a second close
stamp, `active → reloading`, and any change once `closed_at` is set. The adaptation is applied by
`tools/port_v24_cordis.py` (`EPISODE_GUARD_V24` → `EPISODE_GUARD_V29`) and is the one entry in the
composer's `LITERAL_SEQUENCE_ADAPTATIONS` allowlist, where the original literals must still all
survive in order.

**With the 22 attachments enabled, 5 of the 8 gates stay green unchanged:** install 188, inverse 405,
events 1162, concurrency 493, operator 23. Three gates fail because they deliberately mutate tables
directly for fault injection and negative fixtures, and the guard now (correctly) refuses:

| gate | observed failure | why |
|---|---|---|
| kernel (`test_cordis_b5_kernel.py`) | `ObjectNotInPrerequisiteState: episode identity is immutable` raised from `_mutate_bootstrap` | the gate's negative fixtures write immutable columns directly |
| pin (`test_cordis_pin.py`) | fails | its fixtures mutate pin/contribution rows directly |
| debt (`test_cordis_debt.py`) | fails | its fixtures seed and update debt/episode rows directly |

That is the correct behaviour of the guard, not a regression: the tests were written against a
guard-less schema.

**Decision:** the attachments are parked again so the tree stays green, and the port is kept
(branch-aware guard rewriting, the episode adaptation, the composer's declared trigger section, the
literal allowlist). Closing D-G2-21 now needs one bounded sweep: update those three gates so every
direct mutation either is expected to raise the guard or goes through the writer, then re-enable the
attachments and assert the full trigger inventory (22 attachments) in the G2 additions check.

## 1h. D-G2-21 closed — the guards are attached and asserted (2026-12-19)

The sweep is done and the 22 trigger attachments are enabled. Live catalog now reports
**22 non-internal triggers on `v29_cordis`** (was 0), and `_validate_g2_additions` fails closed on
both a missing declared attachment (`g2_trigger_missing`) and an undeclared one
(`g2_trigger_undeclared`), using the manifest's `trigger_attachments` inventory.

**What the sweep changed.** Three gates planted out-of-band facts by writing immutable columns
directly; with the guards attached those writes are refused (correctly). Their `_mutate_bootstrap`
helpers now switch trigger firing off for the fixture session and restore it afterwards:

```sql
RESET ROLE;                                  -- session_replication_role needs the superuser session user
SET session_replication_role = replica;
SET ROLE v29_cordis_executor;                -- fixture writes as the owner
... fixture statements ...
SET session_replication_role = DEFAULT;      -- restored in a finally block
```

That is the honest simulation of an out-of-band tamper: the fixture still plants the fact, and the
guards are only bypassed for that deliberately-labelled fixture, not for the accepted paths.

**Evidence.** 8/8 gates green with the guards attached (kernel 96, install 188, pin 82, inverse 405,
events 1162, debt 136, concurrency 493, operator 23 = 2,585), `g2_accept=pass`,
`g2_evidence=pass`, aggregate 15/15, and the G1 regression unchanged
(`migration_accept=pass_green`, `vectors_pass=5`,
`execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`).

The one predicate adaptation (episode close completion) remains recorded in §1g.

## 1i. D-G2-16 closed on both remaining axes (2026-12-19)

Oracle-ruled, then implemented and measured.

### Axis 1 — direct table `INSERT` by `v29_loader_admin`: **closed**

Ruling: the grants violate G2's stated write boundary and must be revoked in a G2-owned migration;
the revokes must be targeted `INSERT` only, must not become another validator exemption, and the
baseline must be validated at the 1..5 state with the G2 final ACL asserted separately.

Implementation:

- `v29/cordis/schema_v2_adaptations.sql` carries the two targeted revokes inside the declared DDL
  delta; the composer admits `REVOKE <priv> ON TABLE v29_cordis.<t> FROM <role>` and records them as
  `acl_revocations` in the guarded manifest.
- `_accept_g2_registry` now runs **baseline first**: apply 1..5, validate with the unexempted G1
  catalogue, then apply step 7 and assert the G2 surface. The frozen G1 evidence is validated at the
  state it describes and no exemption was added.
- `_validate_g2_ledger_and_additions` asserts every declared revocation with
  `has_table_privilege(...) is False` (`g2_acl_delta`).

Measured: `v29_loader_admin` INSERT on `installs` and `compensation_policies` is `False`, and the
count of table-level INSERT/UPDATE/DELETE grants to `v29_loader_admin`/`v29_runtime`/
`v29_operator`/`v29_readonly` on `v29_cordis` relations is **0**. The audit gate proves both the
effective privilege and that a direct INSERT as the loader login fails with SQLSTATE `42501` and
leaves no row behind.

### Axis 2 — EXECUTE on legacy G1 stubs: **accepted deviation, precisely scoped**

Ruling: keep the grants, do not touch the G1 validator, and record the exact principal/signature
pairs as placeholder callability only, with G3/G4 owning implementation authorization, privilege
revalidation and any narrowing. The inventory stays fail-closed: any additional signature, grantee
or operational behaviour before its owning gate must fail review.

Measured and accepted: **14** fail-closed stubs — `v29_runtime`: `session_cancel`, `session_poll`,
`session_respond`, `session_start`, `session_steer`, `session_wait`; `v29_operator`: `approval_get`,
`approval_issue`, `approval_revoke`, `barrier_resolve`, `request_resolve`, `run_cancel`,
`run_compensate`, `run_reconcile`. Each raises `v29.g1.not_implemented` (`P0001`).

### Also closed in the same pass

The trigger-guard axis: 22 attachments live, asserted as an explicit inventory in both
`_validate_g2_additions` and the audit gate (§1h).

### Final state

`g2_accept=pass`, `g2_evidence=pass gates=8 cases=2585`, nine Cordis gates green
(kernel 96, install 188, pin 82, inverse 405, debt 136, events 1162, concurrency 493, operator 23,
role audit 4565 with 0 parks), aggregate 15/15, and the G1 regression unchanged
(`migration_accept=pass_green`, `vectors_pass=5`,
`execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`).

**G2 is still not closed**: the §4e.1 parks owned by G3/G4, the four port protocols and the scanner
rows remain `not_run`.

| D-G2-08 | C | **28-method 合同已撤回。** `docs/designs/v29-cordis-command-contract.md` 曾把 G2 设计成 28 个独立 SQL 方法，经 EGM Stage 7 四轮评审（blocker 28 → 36 → 21 → 15）仍未收敛。**这不是评审太严，是分解方式错了**：v24 的 Cordis 内核是单个 `advance(p_effect_id, p_outcome)` SECURITY DEFINER 写口 + 172 个 private helper，没有方法级 API；上一版的"不可达路径""无写者"等问题全部来自把它拆成方法。 | 改用 `docs/designs/v29-g2-advance-port.md` 的移植规格。 | 文件已删除；G2 的合同权威是 `v29-g2-advance-port.md`。 |
| D-G2-09 | C | 合同的 method 数为 28，但 `debt_resolve` 是既有 stub 的替换，因此 version 7 delta 是"27 个新函数 + 2 个替换"，target 函数总数 61。 | 用 method 个数推算函数个数会造成 catalog 断言差一。 | Permanent。 |

## 2. Not deviations, but not evidence either

- `v29/.scratch/s1-stage0-2026-12-18/aggregate.log` is private runtime output. It is referenced by the matrix as provenance and is intentionally untracked.
- The Stage-0 gate test reuses the public `accept --profile g2` orchestrator entry rather than introducing a second runner.
- The `pgembed` relocatable PostgreSQL tree (`/Users/wxl/Projects/pgembed/src/pgembed/pginstall`, PostgreSQL 18.4) is the scratch runtime source. It is a local checkout outside this repository; the path is a code constant (`PGINSTALL_SOURCE`) and is not a committed artifact.

## 3. Inherited deviations

| id | status | note |
|---|---|---|
| D1 | open | G0 freeze not signed. Per `docs/plans/v29-personal-governance-reset-2026-12-16.md` the freeze/sign-off ceremony is no longer an execution gate; the freeze index remains the technical consistency reference. |
| D2, D4–D10 | open | Carried from `docs/reviews/v29-g0-deviation-ledger.md`. D4 (V25 per-file vendoring digest) blocks the G3 `vendor` decisions; D6 (JS/TS toolchain) blocks G6; D8 (platform/UID/trusted root) blocks the G3 process profile. |
| F4, F5, F9–F16 | open | Carried from `docs/plans/v29-g2-foundation-adaptation-2026-12-13.md` §4. F4/F7 (live catalog and receipt describing exactly five steps) are partially addressed for the registry but still bind `_validate_live_catalog`'s inventory to `1..5`; F9 binds the G1 vector runner to `[1..5]` and 34 pinned functions; F15 is amended by D-G2-04. |

## 4. Slice B4 deviations (2026-12-18)

The rows in §1 are preserved as historical Stage-0 records; in particular, D-G2-01 and D-G2-03 describe the pre-port comment-only scaffold, not the current 174-function step. The rows below are the open items after accepted B4 revision `5029dd911ead60ffa18ea5bb8c14e59fcc85c648`. D-G2-02 remains open: the `requests` row tested by B4 is a domain command receipt, not a G2 migration acceptance receipt.

| id | sev | deviation | why accepted now | closing condition |
|---|---|---|---|---|
| D-G2-10 | C | Identical committed `command_install` replay returns canonical bytes derived from the stored response with only `disposition` changed to `replay`; it does not return the original committed response bytes verbatim. The stored `requests.response_envelope` remains the authoritative committed response and is not rewritten. | This is the narrow owner-required replay semantics for install idempotence. Replay performs no admission rerun, insert, event allocation or receipt mutation, and the 185-case gate verifies unchanged persisted snapshots. | Explicitly reconcile this amendment in the next revision of the advance contract. |
| D-G2-11 | A | V29 has no physical `installs.policy_ref` or `installs.overlay` columns. B4 keeps both as logical v24 declaration fields but accepts only neutral values on fresh installs (`policy_ref=null`, `overlay={}`); non-neutral declarations fail with `invalid_args` before writes. Policy/overlay execution and persistence semantics are not claimed. | The tested root fixture uses exactly the neutral values, so the first root install can be ported without silently pretending these v24 concepts are represented in v29. The composer still reports `installs.policy_ref` and `installs.overlay` as classified semantic deferrals from the mechanical writer. | Verified V29 semantic mapping, including an audit of overlay-dependent downstream reads, with live gates for the admitted non-neutral forms or an explicit contract amendment removing them. |
| D-G2-12 | A | `contributions.prev_contribution_id` has no V29 column. Logical delta keys still use the v24 ordering vocabulary, and the unexercised contribution write/postcondition path still references that missing physical column (while required v29 contribution digest producers are absent), so it would fail if reached; owner/reuse installs and frozen pin/provider references remain unproven. | The tested ownerless root install deliberately creates zero episodes, contributions and pins, so no unproven contribution write is needed for the accepted slice. The composer reports `contributions.prev_contribution_id` as a classified semantic deferral rather than hiding it. | Establish equivalent ordering and inverse assertions, required descriptor/inverse/contract digest producers and frozen provider references with live gates. |
| D-G2-13 | A | Run creation/sealing, episode retirement projection and contribution state/time transitions retain remaining V24/V29 differences. The accepted root gate creates zero episodes, runs, contributions and pins and therefore exercises none of those write paths. | They are outside the deliberately narrow root-install slice; the root gate does not claim lifecycle, run, contribution-state or pin-projection conformance. | Implement the V29-compatible state transitions and corresponding lifecycle assertions. |
| D-G2-14 | A | V24 unknown/inverse debt diagnostics have not been projected into the V29 `debts` / `debt_resolutions` ledger. The B4 adaptations contain no debt-ledger writer. | No unknown outcome, inverse execution or debt-recovery path is part of the root-install commit/replay gate. | Live unknown-debt and inverse-debt persistence and recovery tests pass. |
| D-G2-15 | C | B4 allocates `events.global_seq` inline from the existing singleton `event_allocator` row instead of replacing the proposed G1 allocator-stub design with a consolidated helper. | The transaction-local singleton update is atomic, requires exactly one allocator row, rolls back with the caller, and is verified for the first event (`global_seq=1`, allocator advanced to `next_global_seq=2`). | Consolidate when the full event slice verifies all event-writing paths without introducing a second allocation authority. |
| D-G2-16 | A | B4 authorizes and verifies only the loader-admin path. When validating the G1 `1..5` prefix under the G2 profile, the G1 ACL validator now ignores later-gate functions named in the guarded manifest; B4 separately proves only `public_execute=0`, one loader EXECUTE grant on `advance`, and no private-helper EXECUTE for the test login. Full role ACL, trigger attachment and direct-write bypass proof remain open. | The exemption prevents later additive DDL from breaking the frozen G1 baseline while the guarded manifest and G2 inventory fail closed on undeclared functions. It is not a complete authorization audit of the new step-7 surface. | Full role matrix, trigger inventory and negative direct-write tests pass. |
| D-G2-17 | C | Step 7 runs with exactly one `SET LOCAL check_function_bodies = off;` because ported helpers reference each other cyclically (the composer reports the cycle among `command_closure`, `command_seed`, `ensure_branch`, `interpret_command` and `interpret_reconcile`). Creation therefore cannot be cited as proof that every unexercised body branch is valid against the v29 schema. | PostgreSQL dependency ordering cannot linearize the reported cycle, so the single-transaction port uses that setting; the accepted root path is still live-gated. The residual risk is explicitly visible in the composer output. | Refactor or otherwise validate the cyclic references and unexercised bodies sufficiently to enable creation-time body checking, or land an equivalent full-body validation gate that explains any remaining exemption. |
| D-G2-18 | C | The final port is not purely mechanical: `v29/cordis/schema_v2_adaptations.sql` carries 12 hand-written replacement definitions (`role_family`, `advance`, `install_payload_valid`, `install_preflight`, `install_delta`, `validate_delta`, `validate_install_domain`, `target_refs`, `lock_closure`, `delta_write_closure_ok`, `validate_and_apply_delta`, `assert_delta_applied`). These encode the actual v29 role shape, Q7 `artifact_kind`, install digest filling, v29-aware dynamic closure SQL and root postconditions; because the adaptation source is present, the composer emits the single `advance` EXECUTE grant once. | The replacements are necessary for real v29 semantics that mechanical renaming cannot infer. Composition suppresses exactly one same-signature original per replacement, keeps the 174-function inventory byte-bound, and the root path is live-gated; fidelity of the unexercised replacement branches remains review debt rather than a hidden rewrite. | The authoritative port contract is reconciled with each replacement and lifecycle/negative gates cover their behavior, or the replacements are folded into an equivalently verified deterministic port source. |
| D-G2-19 | C | Scratch PostgreSQL sockets moved out of the checkout to the short path form `/tmp/v29s-<12 hex>` (with the implementation's `/var/tmp` fallback) because long worktree paths exceed PostgreSQL's Unix-socket limit. `socket_removed` is checked in cleanup proofs but stripped before the frozen G1 receipt/coverage document shape. | This preserves byte-compatible frozen G1 evidence while allowing long RepoPrompt worktree checkouts to run live gates; cleanup still fails closed if the socket directory remains. | A versioned receipt/cleanup contract explicitly represents socket-directory cleanup (or explicitly accepts its exclusion) with validator and negative-matrix coverage. |

## 5. B7-S2 park — events gate output conflicts with the frozen B7 terminal grammar (2026-12-19)

| id | sev | deviation | why accepted now | closing condition |
|---|---|---|---|---|
| D-G2-20 | A | B7-S2 cannot integrate the eight frozen gates without weakening the output contract. The direct command `uv run --frozen python v29/tests/test_cordis_events.py` exits 0 and ends with the accepted final line `[passed] v29 g2 b5 events; cases=1162; vectors_pass=0`, but it also emits the earlier line `[passed] v29 g2 b5 events axes E01-E14`. The B7-S1 gate classifier intentionally treats duplicate `[passed]` lines as ambiguous and classifies the run as `passed_line_count_mismatch`; the integrated `accept --profile g2` probe therefore exited 1 with safe failure `G2GateExecutionError gate=events reason=passed_line_count_mismatch`. | Neither `v29/tests/test_cordis_events.py` nor the B7-S1-owned classifier is in B7-I's file authority. Filtering the intermediate line before classification or accepting exit 0 plus the final count would defeat the explicit duplicate-pass negative case and is not a safe port. The incomplete B7-I runner/test/matrix edits were reverted; D-G2-02 remains open and no G2 receipt/coverage artifact is claimed. | Named investigation I-B7-05: the design owner or B7-E must explicitly reconcile the terminal-output grammar. Either the events gate must emit exactly one terminal `[passed]` line carrying `cases=1162` and `vectors_pass=0` while preserving all 1,162 cases, or the B7 evidence contract must be amended with before/after wording and a negative matrix that still rejects ambiguous duplicate terminal summaries. After that repair, rerun the full B7-S2 integration and close D-G2-02 only under its existing exact condition. |


## 6. B7-S2 closure — migration receipt/coverage evidence and terminal-grammar repair (2026-12-19)

| id | closure | evidence |
|---|---|---|
| D-G2-02 | **Closed.** The exact closing condition is satisfied: the `v29-g2-receipt-v1` / `v29-g2-coverage-v1` schema IDs and domain-separated digests landed with independent validators; the B7-S1 negative matrix is green at 405 cases; real `accept --profile g2` wrote both private artifacts, re-read them, and revalidated the consistent matrix-derived pair. | run `0a57992d-4605-4af8-8fff-7a385a6301ea`; receipt `v29/.scratch/receipts/0a57992d-4605-4af8-8fff-7a385a6301ea-receipt.json` digest `d0dc941e438bbc2c2632ae9454d05b10e8d45b60e4c5a61f41a8b02845472b50`; coverage `v29/.scratch/receipts/0a57992d-4605-4af8-8fff-7a385a6301ea-coverage.json` digest `ed5c5ce98d2ea1cf384278a30d0a95fe4c233feaad4afbb2718f73deb87d3f68`; matrix row-set digest `8c9f600cf3fbaadc12bd2c30feaa5da56a2d9b7103f177b33ae7192e8ab34350`; 8 gates, 2,585 cases; files mode `0600`, parent `0700`; acceptance command `uv run --frozen python v29/tests/test_g2_accept.py && uv run --frozen python -m v29.migrations accept --profile g2` exited 0 |
| D-G2-19 | **Closed.** The versioned G2 cleanup contract explicitly includes `socket_removed`, and the B7-S1 negative matrix rejects `socket_removed=false` as well as nonzero `pg_ctl`, retained postmaster/root, and undestroyed scratch state. The live proof was fully green. | same validated receipt; cleanup keys are exactly `pg_ctl_returncode`, `postmaster_pid_absent`, `root_removed`, `socket_removed`, `destroyed`, plus recomputed `proof_digest`; `test_g2_evidence.py` exited 0 at 405 cases |
| D-G2-20 | **Closed.** I-B7-05 was resolved on main by changing the events progress line to `[axes] v29 g2 b5 events E01-E14 covered`; exactly one terminal `[passed]` line remains with 1,162 cases. The evidence parser and single-terminal-line rule were not amended or weakened. | commit `7f01b7198cbc99811a1bcdcd271a8d8e0999dd69`; integrated events gate classified `pass` in the run above |

Remaining coverage is intentionally incomplete: 2 rows `pass`, 2 `partial`, 11 `not_run`, and 7 non-claims `not_applicable`; the six §4e.1 parks remain visible. (2026-12-21 更新：D-G2-16 已于 §1i 按两条轴关闭；B7 的 inventory/ACL 证据不改变该结论。) **G2 is not closed.**

## 7. D-G2-14 closure — unknown/inverse debt projection (2026-12-21)

| id | closure | evidence |
|---|---|---|
| D-G2-14 | **Closed.** The unknown-effect and inverse-unknown diagnostics are now persisted in `v29_cordis.debts` inside the authoritative transaction, and operator recovery appends `v29_cordis.debt_resolutions`. The closing condition's live unknown-debt and inverse-debt persistence and recovery tests exist and pass. | debt writers `v29/cordis/schema_v2.sql:5911-5952` (`unknown_effect_debt` for `listener_call`→`dispatch` and `host_io`/`run_start`/`model_call`/`tool_call`→`execution`, plus `inverse_unknown_debt`); operator resolution writer `v29/cordis/schema_v2.sql:6484-6563`; `v29/tests/test_cordis_debt.py` D01–D04 (persistence, rollback atomicity, replay non-duplication, dispose barrier) and D06 (`debt_resolve` open→accepted_unknown→resolved); accepted gates debt **136** + operator **23** (`v29-g2-conformance-matrix.md` §§4e/4f, total 2,585) |

This is an append-only closure: the B4 row at §4 (line 324) stays as the historical record of
why the deviation existed. Closing it changes no frozen bytes and no gate count.

## 8. Coverage re-adjudication against current G3/G4 evidence (2026-12-22)

A read-only row audit is recorded in `docs/reviews/v29-g2-coverage-reaudit-2026-12-22.md`. It does not close any deviation or change the normative G2 coverage partition. The active findings are:

- the `G4 authority is absent` reasons for successor readiness and successor creation are stale; G4 now has scoped barrier/successor evidence, but it is not yet bound by the G2 receipt contract;
- pin/coeffect, event modes and concurrency bypass now have downstream scoped evidence and are candidates for `partial` after an explicit coverage-contract decision;
- scanner/driver and the four port protocols remain `not_run`;
- the debt-matrix park reason is refined from “no producer exists” to “no complete Cordis producer matrix”; G3 compensation/settlement evidence includes scoped lanes and explicit fixtures, not a general Cordis debt producer;
- delivery completion, external inverse linkage and fresh execution install remain parked.

The normative matrix rows and the 2 `pass` / 2 `partial` / 11 `not_run` / 7 `not_applicable` partition are unchanged until cross-gate evidence is bound or new G2 gates land.

## 9. D-G2-17 closure — deterministic projection and body checking (2026-12-24)

| id | closure | evidence |
|---|---|---|
| D-G2-17 | **Closed.** The deterministic rewriter now proves consistent UNION projection renames and rewrites the derived consumer to `par.effect_id`; the generated function body diff is limited to `ensure_emission_missing`. The composer forbids `check_function_bodies` overrides and reports the real residual Tarjan SCC (`ensure_branch` / `reconcile_branch`, both PL/pgSQL and creation-order independent) instead of a fabricated pending list. The regenerated full chain applies with PostgreSQL's default body checking enabled. | `uv run --frozen python v29/tests/test_cordis_port_rewriter.py` exit 0, 11 cases; `uv run --frozen python tools/compose_schema_v2.py --write` and `--check` exit 0, 175 functions, schema SHA-256 `ede25cddc96d91ce087866eb85fdf76ff5dea2be592945c1141b9d42e27b8fd8`, step SHA-256 `19fdd975601b20347d8e703e6cce4f65c61da4ea333c8f3cc71b8932743e4283`; `test_g2_registry.py` 48, `test_cordis_install.py` 188, `test_cordis_b5_kernel.py` 96, `test_cordis_role_audit.py` 4565, `test_g2_cross_coverage.py` 344; `uv run --frozen python -m v29.migrations accept --profile g2` exit 0 (`g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6`, `g2_evidence=pass gates=8 cases=2585`); G3 v1/v2 historical contracts 97/100 cases, active v3 5 cases; `uv run --frozen python tools/check_g3_regression.py --through G3-S8 --full` exit 0, 26 gates / 1318 cases plus 19 aggregate commands; M2 Command live 385 cases / 186 live cases, with explicit ensure returning closed `stale_generation` / `ensure_no_work`, not 42703. Contract lineage and exact pins: `docs/reviews/v29-g3-d-g2-17-contract-amendment-2026-12-24.md`. |

This is an append-only closure. The historical B4 row above remains intact. No migration, table, GRANT, or RLS was added; legacy profiles and the version 6 hole remain unchanged. The three classified dynamic-SQL deferrals remain outside PostgreSQL creation-time body checking and are not claimed as validated by this closure.

## 10. G2 closure confirmation (2026-12-25, HEAD `97b562a`)

**Verdict: G2 is not closed; G2-Core is not closed; G2 integrated is not closed.** The authoritative `accept --profile g2` run passed all eight gates (2,585 cases) and produced a valid receipt/coverage pair, but the same coverage artifact remains `incomplete` at 2 `pass` / 2 `partial` / 11 `not_run` / 7 `not_applicable`. M2/M3 focused gates and the role audit were re-run successfully; they do not silently upgrade the normative rows.

The decisive remaining items are: M1 cross-coverage v1 cannot bind M2/M3 evidence; `scanner_driver.upgrade_switch` is not implemented; Driver `prepare`/`finish` remain partial; the other Core rows retain explicit residual matrices; and all six §4e.1 parks remain in the integrated denominator. `D-G2-10`, `D-G2-15` and `D-G2-18` remain open severity-C reconciliation/review debt; `D-G2-17` is closed and is no longer an open item.

Full commands, measured counts, digests, row-by-row reasons and the minimum closure path are recorded in `docs/reviews/v29-g2-closure-confirmation-2026-12-25.md`. This entry changes no production behavior and no normative matrix row result.

## 11. M9 cross-coverage v2 closeout addendum (2026-12-25)

This entry is append-only and does not rewrite the historical §10 verdict. At committed implementation HEAD `ee377925a0836e09ae96dc42ebcf4d6968d76f7c`, the fresh v2 run `f4ba9b8a-4826-4364-901a-778178ae3db7` derived **G2-Core `closed` (9/9 required rows)** and **integrated `incomplete` (9 pass / 2 partial / 4 not_run / 7 not_applicable)**. Document digest: `961762bb6136678b587850988294dc18c20d08ca62eec80a0838fbbdc2f450c8`. The base pair remains `2/2/11/7`, verdict `incomplete`; v1 evidence and the normative matrix digest are unchanged.

Deviation disposition after the M4–M7a evidence binding:

| id | M9 disposition | boundary |
|---|---|---|
| D-G2-10 | closed by M7/M7a scoped evidence | Exact install replay projects only `disposition=replay`; other commands preserve stored bytes; conflict/zero-write and public Command reply contracts are bound. |
| D-G2-15 | accepted severity-C residual | One G2 and one G4 inline allocator update share the singleton; lock/commit/rollback/no-gap evidence is bound. Inline duplication remains; no allocator refactor or second allocator is claimed. |
| D-G2-18 | accepted severity-C residual after M7a | All 23 replacements are reconciled; required Core branches are covered. Unexercised defensive branches remain bounded review debt and are not represented as full branch coverage. |
| D-G2-17 | remains closed | Default body checking and the existing PL/pgSQL SCC/classified dynamic-SQL boundary are unchanged. |
| D-M2-01/02 | production gaps remain | Core-v2 Driver narrowing does not declare the original full production Driver handoff complete. |
| D-M3-03 | v2 supplies scoped coverage | Historical v1 limits are not rewritten; same-actor, unknown physical blocker, and unsupported boundaries remain. |

Integrated blockers remain explicit: `G2-PARK-SUCCESSOR-READY` and `G2-PARK-SUCCESSOR-CREATION` are `partial` pending the M8 28-cell readiness and concurrency matrices; delivery completion, the four outstanding debt producers, external inverse, and fresh install remain `not_run`. M8's uncommitted red files are excluded from M9 source binding and commit. Its observed `delivery`-kind barrier omission requires a successor migration/pin; no frozen step 9 change was made.

Public-safe details are in `docs/reviews/v29-g2-closure-result-v2-2026-12-25.md`. Protective regressions passed: v2 pure `73` cases / `62` case IDs; G2 evidence `405`, accept `60`, v1 cross-coverage `344`, registry `48`, port rewriter `11`; composer `175` functions; full G3 regression `26` gates / `1318` cases and `19` aggregate commands. Raw evidence remains private under ignored `v29/.scratch/g2-cross-coverage-v2/`.

## 12. M9 final source re-pin and authoritative rerun (2026-12-25)

Final review found that the README evidence commit changed an exact source dependency after the prior run. M9 re-pinned all 265 dependency records to the committed README bytes (`269a5fc96d3bd930b40f90119f4783194618910ee646aeba7607413837e6df04`), committed the re-pin as `c00581a3ac85077cd737e399dda4d7d023f59dfe`, and reran the complete v2 derivation at that HEAD. The authoritative run is `5769843d-db20-49fa-a42f-5bcc3cdcf952`; binding-set digest `819a94f1b3b91c40209aacb3db4bbfb2cd08c35c364f2c138f2ceed947f09f03`; source-bindings manifest digest `a308fda92bd36e76d0d3a938cfe5fbfdd520a61da3b51e78bda760a911302791`; document digest `439a65eefa5f8c244f5a39020b3b29a6f2cc3b5e184078cbd6bc775d3e5cb3f1`. The verdict remains Core `closed` 9/9 and integrated `incomplete` at `9/2/4/7`. No pinned source byte changed after this run; only this append-only ledger note, the non-pinned matrix appendix, and the public result report were updated.


## 13. M8-R successor-ready addition (2026-12-26)

Append-only. This entry records the M8-R milestone closeout (`docs/reviews/v29-g2-closure-m8-r.md`)
and does not rewrite §1–§12 or the historical M9 v2 result.

**Two narrow addenda** (both authorized 2026-12-26; neither is an M9 runner/pin change):

| id | scope | change | reason |
|---|---|---|---|
| A | `v29/tests/vectors/g2-core-matrices-v2.json` | `source_pins["v29/migrations.py"]` `e1761f58…0e01` → `9edfac00911bdbb6ccdf77eca736b505587503f77145a5efaab492e2d4bbe009` | R1 legitimately edits `v29/migrations.py`; `test_g2_core_matrices.py` failed on `source pin drift: v29/migrations.py`. 28 pins checked, only this one drifted; no cells/counts/oracle/M9 runner/pins changed. |
| B | `v29/tests/fv2_final_migration_revalidation_harness.py` | `_prepare_negative_fixture` unknown probe changed from fixed `(8, "0008_unknown", ZERO_DIGEST)` to dynamic `max(migrations.MIGRATION_CATALOG)+1` / `f"{unknown_version:04d}_unknown"`, with matching writes text and `FIXTURE_DEFINITIONS["unknown_higher_version"]["construction"]` | the `2a794e1` harness used registered version 8 (`0008_exec_obligations`, registered since `0d8fdbf`) as an unknown-version probe, failing G3-S8 `test_g3_registry_catalog.py` at the production baseline; after the fix it passes (`cases=13; stage=G3-S8`). No historical candidate JSON/evidence modified. |

`test_fv2_validation.py` passed `595` cases when its referenced untracked historical docs
were temporarily present for local validation; those main-repo untracked files were
temporarily copied into the worktree and deleted afterward and are NOT part of the
milestone write set.

**32-lane evidence** (`v29/tests/test_g2_successor_ready.py --live`, worktree HEAD
`7be919d9183cae066bb1eb67a0158b01eebf6c3a`): 32 unique `[lane]` in exact R01–R32 order
(first `ready.delivery.open`, last `debt_barrier.barrier_before_resolve`); final line
`[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass`. R01–R28 = 21 B + 7 P plus
mixed-debt subtest in the exact plan §5 order. R29–R32 = real two-participant competition
lanes on `v29_cordis.runs` / `v29_cordis.debts` with S0→S1→S2 ordering proved by an
independent read-only observer. Cluster A `g4r-upgrade` (g4v2→g4r applies `[13]`, exact
ledger, bad-ready rejected `g4r_upgrade_invalid`, pre-marker rollback, no-op reapply `[]`);
Cluster B `g4r-fresh` (fresh g4r applies 12 steps, exact ledger, reapply `[]`,
ACL/execution-dispute/debt_resolve contract, R01–R28, competition). Both clusters
created and destroyed; all cleanup proofs true. R31/R32 precondition provenance is
`production_dispute_after_r29`: the contract §6.1 preferred `production_debt_run` path was
diagnosed unreachable (`session_refresh_run` leaves the run at `blocked_unknown` with
`ended_at NULL`), so per the contract's fallback clause the open debt was seeded on another
clean stage-5 run through the same production `g4_report_execution_debt` entry after R29;
no fixture fallback, no open question.

Protective regressions all exit 0: evidence 405, accept 60, cross-coverage 344, cross-coverage
v2 73/62, registry 48, port rewriter 11, contracts 399 (`migration_accept=pass_green
vectors_pass=5`), role audit 4565, M2 command 610/266, M2 driver 128/74, settlement 130,
terminal barrier 9/43, lifecycle recovery 50/43785, core matrices 6345/4976, accept
`--profile g2` (`g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6`, `g2_evidence=pass
gates=8 cases=2585`), and G3 regression 26 gates / 1318 cases with 19 aggregate commands
(`execution_sha256_unchanged=true`, G1 SHA unchanged).

**Four remaining deferred parks** stay deferred/not_run, not NA, denominator unchanged:
`G2-PARK-DELIVERY-COMPLETION`, `G2-PARK-DEBT-MATRIX`, `G2-PARK-EXTERNAL-INVERSE`,
`G2-PARK-FRESH-INSTALL`. M8-C's 7 cells (`dual_steer.*`, `steer_order.*`) remain `not_run`,
excluded; no `session_steer` change, no `--skip-steer`, no 39-lane rerun.

**M9 is not recomputed.** Historical 22 rows, marked rows, v1/v2 scope and `9/2/4/7` remain
unchanged; binding-set `819a94f1b3b91c40209aacb3db4bbfb2cd08c35c364f2c138f2ceed947f09f03`
and manifest `a308fda92bd36e76d0d3a938cfe5fbfdd520a61da3b51e78bda760a911302791` do not
cover the new tree (`v29/README.md` is an EXACT dependency and now has new bytes). A separate
M9 successor binding revision is required. M8-R does not claim integrated/full G2 closed.

## 2026-12-26 integrated M2/M3 successor re-evaluation

The M2 port remediation and M3 recovery fault-cleanup branches were merged into `main` without
replacing main's later Command, G4, or G5 behavior. The Driver keeps main's transaction-local
finish reread, while Session/Driver adopt the branch remediations; M2/M3 focused live gates and
the full G3 protective regression pass. The cross-coverage v2 gate contracts were updated to the
actual merged outputs (M2 Session 357/87, M2 Driver 258/187, M3 Recovery 37/296, M4 driver-core
435/45), and the source bindings were re-pinned to the integrated tree.

Authoritative run: `64c062d8-4fba-48b9-a664-5e467ff85eed`; binding-set
`705067a73db2d533c78f6a649717f0e7c5b00f72f69dce01c498e8814b3ebf27`; manifest
`93de3e301ef06dde585ee5a933b4f7a5d8c0fb718881909cc0e98d4abf5f922d`; document digest
`6ed0abc1f344aa01d5f2c5f362ffb41f9258c8406fa963b88f3ef997796abea6`. The verdict remains
Core `closed` at `9/2/4/7` and integrated `incomplete`; this successor run does not close the four
deferred parks or change the protective denominator.

## 14. M9 final-r16 successor binding（2026-12-29）

Append-only. 本节不修改 §1–§13 的历史状态、矩阵 marked rows、历史 v2 result 或分母。

主工作区 final-r16 已正式绑定并实测 R+C 与 R-only。R+C run
`3cfb931b-4a2c-46dc-a292-aefd2c34fef3` 的 assessed 为 **`11/0/4/7`**，R-only run
`ca9da695-66ee-417f-b134-ae3dfd2e639d` 为 **`10/1/4/7`**；Core `closed`，Integrated
`incomplete`。final-r14 仅保留为 predecessor 历史。READY 的 32 个 g4r lanes 与 CREATION 的 7 个 g4r lanes 均为真实 exit 0
和 cleanup=pass；四个 deferred park 与七个 non-claim 不被关闭。

| 坐标 | R+C | R-only |
|---|---|---|
| result document digest | `eaf3b998244b365a8a2a9119d4d8235eb2aa1beb33e584553fb69f417e50938f` | `f06ce480d6b4ab6d453827213b1d61a33e9d0a749bee9a186bb21f26c2509a52` |
| raw result SHA-256 | `c1d795124ce7806d209edc119c3daa187373a441aed7f9fb80b854747a0e294c` | `81cb6bc19c15b788afa20a4563f7ce1eff367ff70d77e859f50f92bbf09ac6d2` |
| scope manifest | `2eb68dea53440ca3ef8402c911dd0f6c9083d88011d4f2850ea4af39258d62e4` | 同左 |
| source-bindings manifest | `3eed04c3fab030b397ca9b2cdecc05fefd3423b39a3e735e4aa8e9eb65ecf66a` | 同左 |
| binding-set digest | `53f813a161471871638370fb6df5b25fadd4951a6c9f5e9754d65ad3958342af` | 同左 |

正式命令：`PYTHONPATH=. .venv/bin/python -m v29.g2_cross_coverage_v2 --successor` 与
`--successor --r-only`，均 exit 0；successor pure 209 cases、v2 pure 73 cases。final-r15 的
生产原始 drift 不一致已保留，final-r16 统一 helper 后两跑通过。
真实 exit code、selector/self/untracked rehash、predecessor、TOCTOU、binding 原子写入和
M8-C production chain 均经过独立 Review。基线 `5fd13885` 的旧 matrix pins 与五个 Harness
DB-contact 文件未登记问题已作为受审 fixture 变更记录，不改 matrix cell/count/oracle。

完整证据：`docs/reviews/v29-g2-closure-result-v3-2026-12-29.md`。Integrated 仍未闭合，
生产未激活，G7/G7-X/H1–H4 未验收；不得把本结果外推为完整 G2、完整 G7 或 `15/0/0/7`。

**Supersession 与 pre-commit 边界：** final-r16 明确 supersede `v29/README.md`
Pre-G7 段的 final-r6 坐标，该段仅作 predecessor 历史；README 保留旧坐标是因为它是
final-r16 的绑定输入，不得为修文案再改。`candidate.diff_sha256` 是
advisory/unverified 自记录，不参与 `verify_binding_file` 或结果派生；后续 matrix/ledger/result
收尾编辑不会强制它等于当前 working diff。final-r16 是 pre-commit binding，提交后依赖数和
untracked 集合会变化，基于新 HEAD 的结论必须重新 emit 并重跑，不能复用旧 run。
