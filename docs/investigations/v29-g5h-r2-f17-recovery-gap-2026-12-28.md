# Investigation: V29 G5H-R2 F17 Projection-Only Recovery Gap

**Date:** 2026-12-28
**Current-tree scope:** `fef46fd1`
**Method:** static source/SQL/test trace, targeted line verification, Context Builder + pair investigation + Oracle synthesis; the pair also ran the existing GC-08 gate and two scratch PostgreSQL probes. No source or test files were changed.

## Summary

F17 is **not blocked by the Cordis schema**, and the repository does contain real V25 settlement writers, a GC-08 Cordis projector, and a worker recovery handoff. The defensible root cause is **wrong fault-boundary selection plus missing composed integration evidence**: existing tests separately prove real-writer settlement/projection and seeded-fact worker recovery, but no committed fixture combines real V25 settlement, interruption before projection, a fresh opt-in Harness worker, and non-vacuous zero Harness/T1/T2/G5/re-settlement assertions.

F17 should therefore remain **OPEN / NOT VERIFIED**. The current `COVERED-BY-EXISTING-TEST` reclassification is stronger than the cited test supports.

## Symptoms

- The R2 fault matrix lacks a demonstrated F17 fixture with the complete Oracle-required predicate (`docs/reviews/v29-g5h-r2-08-oracle-review.md:17-19`).
- The earlier `BLOCKED-by-schema` diagnosis looked for an illegal Harness-local stream/effect state instead of an interruption between independent V25 and Cordis commits.
- Current status documents disagree: `docs/reviews/v29-g5h-r2-conformance.md:21,43` still says `BLOCKED-by-schema`; `docs/reviews/v29-g5h-r2-08-fix-status.md:13` and `docs/reviews/v29-g5h-r2-07-residual-ledger.md:29` now say `COVERED-BY-EXISTING-TEST`; the Oracle requirement is `OPEN — fixture not demonstrated`.

## Background / Prior Research

- Commit `dd731397` (`v29: reclassify f17 as covered by the v25 projection test`) changed only `docs/reviews/v29-g5h-r2-07-residual-ledger.md` and `docs/reviews/v29-g5h-r2-08-fix-status.md` (2 insertions, 2 deletions). It added no test or runtime implementation.
- The pair's live checks ran at `4f878bff`. `git diff --stat 4f878bff..fef46fd1 --` the central worker, driver, projector, GC-08 test, Harness composition/gateway, and migration files is empty, so those checks remain relevant to the cited current code. Final line references below were spot-checked at `fef46fd1`.
- No external provider or network research was needed.
- **Concurrent-worktree note:** after the evidence capture and Oracle synthesis, unrelated working-tree edits appeared for a new migration 24 / verified-replay path and registry tests. They were left untouched. `worker.py`, `cordis_sql_driver.py`, `settlement_projection.py`, and `test_settlement_projection.py` still had no diff; the `harness_runtime_compose.py` diff was confined to `_committed_replay`. No new F17 fixture appeared. File:line references and migration numbering in this report are scoped to committed HEAD `fef46fd1`, not those later uncommitted edits.

## Investigator Findings

### 1. The two authorities and their durable facts

| Authority | Durable representation | Writer / consumer |
|---|---|---|
| Cordis claim and projection | `v29_cordis.effects` status/token/outcome; `v29_cordis.requests` for versioned writer replay; ordinary Cordis successors/events | Claim via `CordisSqlDriver.step()`; projection through `SettlementProjectionWriter.project_effect()` → `driver.advance()` / `advance_v2()` |
| V25 committed settlement | `v29_exec.execution_records`, `outcome_receipts`, `settle_receipts`, `tool_result_records`, `external_obligations` | `NativeOwnerExecute` → `PermitAuthorityTransport` → `PermitSqlAdapter.record_outcome()` / `settle()` |
| Harness attempt facts | Harness prepared/dispatched/terminal events and attempt records | T1 admission and T2 dispatch, reached through the Harness gateway send path |
| G5 execution | `pgagent_wasm.step_receipts` | T2 `G5DispatchTransaction` execution |
| Durable run stream | `v29_cordis.run_stream_entries` | Harness/runtime stream projection; it is not the V25 settlement authority |

The V25 obligation table explicitly describes `effect_id`, `run_id`, `episode_id`, and `fiber_id` as logical references with **intentionally no cross-schema foreign key** (`v29/exec/schema_v1.sql:289-295`). That does not by itself prove reachability, but it confirms that V25 settlement is not schema-equated with Cordis terminal settlement.

### 2. The interrupted state is schema-legal

The required pre-recovery Cordis row is:

```text
kind           = tool_call
status         = claimed
attempt/fence  = original claimed values
claim_owner    = original owner
lease_until    = non-NULL
outcome        = NULL
outcome_digest = NULL
settled_at     = NULL
```

This satisfies:

- `effects_claim_shape` (`v29/cordis/schema_v1.sql:548`);
- `effects_terminal_outcome_shape`, which requires NULL outcome fields for `claimed` (`v29/cordis/schema_v1.sql:549`);
- `effects_terminal_settled`, which requires `settled_at` to remain NULL while claimed (`v29/cordis/schema_v1.sql:551`).

At the same time, the V25 chain may legally contain one settled execution, a visible outcome receipt, one settle receipt, a settled ToolResultRecord, and a settled obligation. `effects_terminal_outcome_shape` constrains only the Cordis row; it does not constrain those independent V25 facts.

**Conclusion:** a committed V25 fact chain can coexist with a still-claimed Cordis effect without violating the cited constraints.

### 3. Real writers can create the exact recovery window

The following sequence uses production authority APIs, not `seed_v25_settlement` direct DML:

| Order | Operation | Commit boundary / durable result | Evidence |
|---:|---|---|---|
| 1 | Start a run and settle a deterministic model response that requests one process tool | Creates a real ready tool successor | `v29/tests/test_settlement_projection.py:231-273` |
| 2 | `CordisSqlDriver.step()` claims that tool | `advance_v2` claim commits; original attempt/fence/owner are returned | `v29/runtime/cordis_sql_driver.py:189-205`; helper at `v29/tests/test_settlement_projection.py:252-273` |
| 3 | Build the process invocation/record and an obligation-create envelope bound to the actual effect/run/episode/fiber | No Cordis terminal write | `v29/tests/test_settlement_projection.py:303-325` |
| 4 | `NativeOwnerExecute.execute()` creates/claims the V25 execution and commits its boundary | Independent V25 transactions | `v29/exec/native.py:614-690`; real invocation at `v29/tests/test_settlement_projection.py:327-338` |
| 5 | `PermitSqlAdapter.record_outcome()` | Writes evidence/outcome receipt, pending ToolResultRecord, and `RECEIPTED` execution state | `v29/exec/ledger.py:885-1016` |
| 6 | `PermitSqlAdapter.settle()` | Inserts `settle_receipts`, changes execution to `SETTLED`, promotes ToolResultRecord to `settled`, and advances the obligation | `v29/exec/ledger.py:713-833` |
| 7 | **Interrupt here** | V25 facts are committed; the Cordis effect is still claimed and unprojected | The real lane has exactly this state immediately before `test_settlement_projection.py:378-380` |
| 8 | On recovery, `SettlementProjectionWriter.project_effect()` validates facts and calls Cordis `advance` / `advance_v2` | First Cordis terminal projection | `v29/runtime/settlement_projection.py:266-310` |

The real-process test independently verifies one `OP_RECORD_OUTCOME` before one `OP_SETTLE`, a settled ToolResultRecord on the real effect identity, matching process-input digest, `core_state='SETTLED'`, and exactly one settle receipt (`v29/tests/test_settlement_projection.py:340-376`). It then invokes the projector manually at `:378-380`.

`PermitAuthorityTransport` commits each successful typed operation and only then invokes `after_commit_hook` (`v29/exec/native.py:655-679`). This supplies an optional strong crash boundary: a child can exit on `OP_SETTLE` after commit and before returning to any code that could project Cordis.

### 4. GC-08 consumes the actual V25 facts

`SettlementProjectionWriter` is a real cross-authority projector, not a Harness-local result formatter:

- `_obligation_row()` requires exactly one obligation for the effect (`v29/runtime/settlement_projection.py:85-102`).
- `_facts()` joins the settle receipt, outcome receipt, execution record, and Cordis effect; for responded outcomes it also reads the ToolResultRecord (`:104-155`).
- `_validate_facts()` checks obligation identity/state, visible matching outcome, `SETTLED` execution, ticket/fence identity, effect kind/run, input digest alignment, and the exact original Cordis claim token while claimed (`:158-196`).
- `_response_body()` requires a settled ToolResultRecord bound to the same effect and matching response digest/body shape (`:216-265`).
- `project_effect()` maps `responded_ok`/`responded_error` to v1 success/failure, `send_uncertain` to v1 unknown, and `known_not_sent` to v2 not_sent (`:266-310`).

For responded v1 projections, replay is established by terminal-envelope digest equality; no extra `requests` row is required. The `settlement_not_sent` request receipt is specific to the v2 `known_not_sent` branch (`:197-214`, `:286-295`). The real responded-process test explicitly expects request rows unchanged across projection (`v29/tests/test_settlement_projection.py:377-394`).

### 5. The worker recovery path exists and runs before dispatch

`RuntimeWorker` stores `settlement_projection` and `harness_opt_in` at `v29/runtime/worker.py:119-133`. In `drive()`:

1. It selects a step and calls `_project()` at `:183-190`.
2. `committed` or `replay` appends `disposition='projection_recovery'`, increments the count, and continues at `:191-199`.
3. `refused` stops at `:200-207`.
4. A selected `projection_recovery_only` step whose projection is not runnable stops with `projection_recovery_not_run` at `:208-214`, rather than falling through to dispatch.
5. Only after those branches does `_owner()` call `gateway.start()` at `:216` (implementation `:135-141`), and `gateway.send()` occurs at `:227`.
6. Legacy `driver.settle()` is much later at `:290-295` and is not reached for a successful recovery.

Therefore, for the selected recoverable effect, `harness_opt_in=True` does not inhibit GC-08 recovery; projection occurs before Harness ownership, composition, T1, T2, or G5.

Two qualifications are essential:

- **Ready siblings mask recovery.** `CordisSqlDriver.step()` queries ready model/tool effects first (`v29/runtime/cordis_sql_driver.py:153-160`). Only when no ready row exists does it query claimed effects joined to obligations and settle receipts and return the original token with `projection_recovery_only=True` (`:162-186`). Recovery is projection-first **for the selected effect**, not globally recovery-first across all runnable work.
- **A successful tool projection can create a ready model successor.** With `max_steps > 1`, the next worker iteration can legitimately dispatch that successor. An F17 measurement of the recovery step must use `max_steps=1` and actual send/start counters.

The separate `SqlCordisDriverPort.prepare()` / `ProjectionRecovery` API is not the `RuntimeWorker` fixture target; the worker-compatible path is `CordisSqlDriver.step()` above.

### 6. S1/G5 T2 is the wrong producing lane

`G5DispatchTransaction._run()` appends `harness.dispatched`, rechecks the claim, invokes G5, performs optional CAS, advances Cordis, and appends the terminal event (`v29/runtime/harness_dispatch.py:309-380`). These operations belong to one T2 transaction; the path does not call V25 `record_outcome()` or `settle()`.

Consequently:

- interruption before T2 commit does not leave committed V25 settlement facts;
- successful T2 commit writes G5/Cordis/Harness facts together;
- neither case is F17's “V25 committed / Cordis projection absent” window.

F17 must inject the fault **between V25 `OP_SETTLE` commit and GC-08 Cordis projection**, not inside S1 T2.

### 7. Existing tests do not cover the complete F17 predicate

| Existing coverage | What it proves | What it does not prove |
|---|---|---|
| Real process lane, `v29/tests/test_settlement_projection.py:277-400` | Real `NativeOwnerExecute` settlement for a real claimed tool, manual projection/replay, no process respawn | No interruption into a fresh opt-in worker; no Harness/T1/T2/G5 instrumentation |
| Crash lane, `:586-617` | Fresh worker discovers a claimed recovery candidate, projects it, and performs zero sends on a stub gateway | Uses direct-DML `seed_v25_settlement()` (`:154-226`), `known_not_sent`, non-opt-in worker, and non-Harness `CountingGateway` |
| Opt-in live smoke, `v29/tests/test_harness_runtime_smoke_live.py:95-132` | Real `PerAttemptHarnessGateway` + `RuntimeWorker(..., harness_opt_in=True)` | No `settlement_projection` configured and no committed-V25 interrupted premise |
| M2 typed recovery test, `v29/tests/test_m2_driver_port.py:1477-1520` | Typed `prepare()` projection-only handoff over seeded facts | Not `RuntimeWorker.drive()` F17 evidence |

The GC-08 world's `g4v2` profile includes migrations through settlement projection 12 but not G5/Harness migrations 14–23; `g5h` includes them (`v29/migrations.py:170-250`). Thus zero-T1/T2/G5 assertions made only in the GC-08 `g4v2` world would be vacuous: those execution paths and `step_receipts` are absent there.

**Missing evidence, precisely:** one `g5h` fixture that sequences (a) real owner-produced V25 facts, (b) interruption, (c) fresh opt-in Harness worker with GC-08 projection, and (d) non-vacuous zero-send/T1/T2/G5/re-settlement assertions.

### 8. Scratch checks support reachability but are not F17 acceptance

The pair reported:

1. `uv run python v29/tests/test_settlement_projection.py` → `[passed] v29 settlement projection; cases=130`, exit 0. This confirms the existing component gate, not the composed F17 case.
2. A seeded, responded tool recovery probe with `max_steps=1` produced one `projection_recovery`, zero starts/sends, and left one ready model successor. With `max_steps=2`, the worker sent that successor (`sends=1`) while `steps` still equaled 1. Therefore `steps == 1` is not a zero-resend assertion.
3. A probe with one ready sibling dispatched that sibling and left the settled-but-unprojected effect claimed. This confirms the ready-first selection caveat.

These were disposable scratch-database probes using seeded facts, not the required real-writer + real-Harness F17 fixture. They are supporting reachability/fixture-design evidence only.

## Investigation Log

### Phase 1 — Normative boundary

**Hypothesis:** F17 requires an illegal Harness stream/effect state.
**Finding:** The Oracle defines a cross-authority interruption after V25 settlement and before Cordis projection.
**Evidence:** `docs/reviews/v29-g5h-r2-08-oracle-review.md:17-19`.
**Conclusion:** Harness-local schema framing eliminated.

### Phase 2 — State legality and real producer

**Hypothesis:** Only direct DML can create the prerequisite state.
**Finding:** The real native process lane reaches the exact state immediately before its manual projector call.
**Evidence:** `v29/tests/test_settlement_projection.py:277-380`; `v29/exec/native.py:614-690`; `v29/exec/ledger.py:713-833,885-1016`.
**Conclusion:** Real writer present; schema blocker eliminated.

### Phase 3 — Recovery behavior

**Hypothesis:** Recovery requires resend, T1/T2/G5, reclaim, or a second settlement.
**Finding:** The driver re-reads the original claim token and the worker projects before gateway start/send and legacy settle.
**Evidence:** `v29/runtime/cordis_sql_driver.py:162-186`; `v29/runtime/worker.py:183-227,290-295`.
**Conclusion:** Worker-compatible recovery handoff present; ready-sibling and successor qualifications identified.

### Phase 4 — Coverage and counterevidence

**Hypothesis:** The 130-case GC-08 gate already proves F17.
**Finding:** Real-writer and fresh-worker recovery are separate fixture halves; no committed test combines them with opt-in Harness in `g5h`.
**Evidence:** test matrix above; `v29/migrations.py:170-250`; commit `dd731397` changed documentation only.
**Conclusion:** `COVERED-BY-EXISTING-TEST` eliminated; F17 remains open.

## Root Cause

### Primary: incorrect fault-boundary selection

The earlier investigation searched inside the S1/G5 atomic transaction and treated `effects_terminal_outcome_shape` as the blocker. That transaction neither writes V25 settlement facts nor exposes a committed-G5/unprojected-Cordis state. The actual F17 boundary is:

```text
V25 OP_SETTLE commit
        │
        ├──── F17 interruption
        ▼
SettlementProjectionWriter.project_effect()
        │
        ▼
Cordis advance / advance_v2 commit
```

### Secondary: fragmented integration evidence

The repository has both necessary fixture halves but not their composition:

- real native owner → committed V25 facts → manual GC-08 projection;
- direct-DML facts → fresh non-opt-in worker → zero-send recovery.

No committed test exercises the full R2 conjunction in an environment where Harness/T1/T2/G5 could actually run.

### Scope distinction: no generic production bridge was found

The investigation did not find an automatic generic composition root that routes arbitrary worker dispatches through `NativeOwnerExecute` and then projection. `V25ProcessInvoker` is an adapter, not evidence of such a router (`v29/runtime/harness_process_v25.py:30`); `PerAttemptHarnessGateway` serves the S1 path (`v29/runtime/harness_runtime_compose.py:95-174`). The R2 plan also excludes V25 obligations from the S1-wasm path (`docs/plans/v29-g5h-r2-production-harness-wiring-2026-12-27.md:83`).

That broader production-integration gap must not be denied. It is **not**, however, a blocker for the bounded F17 fixture, whose premise may be constructed by sequencing the two existing real authority writers before constructing the recovery worker.

### Scheduling limitation to keep explicit

If “recovery priority” is later interpreted as “recover all settled claimed effects before dispatching any ready sibling,” the current ready-first `CordisSqlDriver.step()` does not satisfy that stronger property. The Oracle's bounded fixture can avoid this ambiguity by requiring zero ready siblings. Mixed-ready global priority would be a separate product decision, not something the proposed fixture proves.

## Eliminated Hypotheses

1. **Schema prevents the recovery window.** Eliminated by the claimed-row constraints and independent V25 writers (`v29/cordis/schema_v1.sql:548-551`; `v29/exec/schema_v1.sql:289-295`).
2. **No real V25 settlement writer exists.** Eliminated by `NativeOwnerExecute` / `PermitSqlAdapter` and the real-process test (`v29/tests/test_settlement_projection.py:277-376`).
3. **No real Cordis projector exists.** Eliminated by `SettlementProjectionWriter.project_effect()` and its V25 fact validation (`v29/runtime/settlement_projection.py:85-196,266-310`).
4. **The worker must resend before recovery.** Eliminated for the selected recovery candidate by pre-start/pre-send projection (`v29/runtime/worker.py:183-227`).
5. **The existing crash lane proves full F17.** Eliminated by direct-DML facts, no opt-in Harness gateway, and the `g4v2` world's missing G5/Harness migrations (`v29/tests/test_settlement_projection.py:154-226,586-617`; `v29/migrations.py:170-250`).
6. **Direct DML is required for the positive fixture.** Eliminated for a real `tool_call`: the existing process lane already produces the necessary facts through the native owner.
7. **Every projection needs a new `requests` row.** Eliminated: only v2 `known_not_sent` uses `settlement_not_sent`; responded v1 replay uses terminal digest equality.
8. **`steps == 1` proves zero send.** Eliminated by the pair's `max_steps=2` probe, which observed `steps=1` and `sends=1`.
9. **A second worker drive is the replay oracle.** Eliminated: once terminal, the original effect is no longer a claimed recovery candidate; explicit projector replay is the correct check.

## Recommended Fixture Plan

### Fixture identity

Suggested case:

```text
F17-A: real native process `responded_ok`
       → interrupt after V25 settle
       → fresh opt-in Harness worker
       → exactly one Cordis projection, zero repeated execution/settlement
```

Use a real **`tool_call`**. The real-process producer and required settled ToolResultRecord are already demonstrated for this kind. The selected evidence does not establish the same real-writer coverage for arbitrary `model_call` production; do not broaden F17-A into that claim.

### Stage A — Build a non-vacuous `g5h` world

1. Reuse the `g5h` live-world/toolchain setup represented by `v29/tests/test_harness_dispatch_live.py:760-810` and the real opt-in composition pattern in `v29/tests/test_harness_runtime_smoke_live.py:75-132`.
2. Adapt the GC-08 process-tool provider, runner, compensation policy, and formal session/start helpers from `v29/tests/test_settlement_projection.py:80-130,231-273`. Do not assume the R1 world already contains those GC-08 prerequisites.
3. Use fresh authenticated writer/observer connections for recovery. Keep test-only provisioning DML disclosed and separate from the target claim/settlement chain.
4. Install spies before any lazy Harness composition can occur.

### Stage B — Create the real claimed tool and prove isolation

1. Start a run through the formal session API.
2. Claim the initial model effect and settle a deterministic one-tool response through the existing Cordis writer.
3. Refresh and claim the resulting `gc08.process` tool effect using `CordisSqlDriver.step()` (`test_settlement_projection.py:231-273`).
4. Save the returned effect ID and original token for comparison only; do not inject them into the recovery worker.
5. Assert the target is `claimed`, its outcome/digest/settled_at are NULL, and **zero other ready model/tool effects** exist.

The initial model settlement is setup. Recovery-phase zero-settlement counters start after this setup.

### Stage C — Commit real V25 facts, then interrupt

1. Follow `run_real_process_projection_lane()` through `NativeOwnerExecute.execute()` (`v29/tests/test_settlement_projection.py:277-376`). Bind the obligation envelope to the actual claimed row's effect/run/episode/fiber identities (`:318-325`).
2. Require `stage='settled'`, `outcome='responded_ok'`, one process spawn, one outcome write, then one settle write.
3. **Do not call `project_effect()` on the original path.** Abandon the original owner/Cordis connections and objects.
4. For stronger crash evidence, run the owner portion in a child and use `PermitAuthorityTransport.after_commit_hook` to exit on `OP_SETTLE`; the hook runs after commit and IDLE verification (`v29/exec/native.py:655-679`). Independently verify committed facts—exit status alone is insufficient.

### Stage D — Independently prove the interrupted state

From a fresh observer, require:

```text
Cordis target:
  status='claimed'; original attempt/fence/owner unchanged
  outcome IS NULL; outcome_digest IS NULL; settled_at IS NULL
  ready model/tool siblings = 0

V25 target:
  exactly one obligation for the effect; state='settled'
  exactly one settle receipt for the execution
  execution.core_state='SETTLED'
  exactly one visible matching outcome receipt
  exactly one settled ToolResultRecord bound to the effect
  input/response/ticket/fence identities and digests aligned

External process:
  spawn count = 1
```

Snapshot execution/receipt/result/obligation rows, Cordis effect and successors, Harness events/attempts, `pgagent_wasm.step_receipts`, request rows, and spawn count before recovery.

### Stage E — Recover through the real opt-in worker

Construct on fresh connections:

```text
CordisSqlDriver
  + SettlementProjectionWriter
  + HarnessRuntimeComposition / PerAttemptHarnessGateway
  + RoutingGateway(enabled=True)
  + RuntimeWorker(max_steps=1,
                  harness_opt_in=True,
                  settlement_projection=writer)
```

The production-shaped composition pattern is at `v29/tests/test_harness_runtime_smoke_live.py:95-132`; `PerAttemptHarnessGateway.send()` builds composition and delegates to the Harness gateway only if called (`v29/runtime/harness_runtime_compose.py:140-174`).

Call `worker.drive(run_id)` with only the run ID. Wrap, without replacing, `driver.step()` to verify it returns the original effect/token and `projection_recovery_only=True`.

`max_steps=1` is mandatory for this measurement: successful tool projection may leave a ready model successor, which must remain undispatched.

### Stage F — Required zero/one assertions

Measure both method entry and durable deltas. A forbidden-call exception alone is insufficient because worker/composition boundaries catch ordinary exceptions.

| Property | Required recovery evidence |
|---|---|
| Projection | `project_effect()` called once, disposition `committed`; one legitimate target `driver.advance()` call |
| Worker trail | Exactly one entry: target effect/kind, `disposition='projection_recovery'`, `projection='committed'`, and `receipt.disposition='committed'` |
| No Harness resend | Routing/model/Harness `start` and `send` counters all zero |
| No composition | `HarnessRuntimeComposition.build` counter zero |
| No T1 | `SqlAttemptAdmission.admit` and admission commit counters zero; no new prepared attempt/event |
| No T2 | `G5DispatchTransaction.execute` and T2 commit counters zero; no new dispatched/terminal Harness events |
| No G5 | G5 invoker / `execute_step` counters zero; isolated `pgagent_wasm.step_receipts` delta zero |
| No V25 re-settlement | Owner execute/recover, `record_outcome`, and `settle` counters zero; V25 snapshots unchanged |
| No external retry | Process spawn count remains 1 |
| No legacy Cordis settlement | Direct spy on `CordisSqlDriver.settle` equals zero |
| No fresh claim | Cordis claim writer counter for the target equals zero; original token was reused |
| Correct terminal | Target becomes `succeeded`, outcome digest matches the restored success envelope, claim fields clear, `settled_at` is set |
| Successor isolation | Expected ready model successor exists but was not dispatched |
| Request rows | Unchanged for this responded v1 case |

**Correction:** projection recovery trail entries do contain a projection `receipt` (`v29/runtime/worker.py:191-198`). Absence of `receipt` is not a valid legacy-settle assertion; use the direct `driver.settle` spy.

### Stage G — Prove replay separately

After successful worker recovery, call the real projector explicitly with the saved original token:

```text
project_effect(run_id, original_effect_id, original_token)
  → disposition='replay'
```

Require unchanged terminal envelope/digest, successors, V25 rows, Harness/G5 rows, request rows, and spawn count. Do not use a second unrestricted `worker.drive()` as the replay oracle; it may select the ready successor instead.

### Stage H — Add a positive non-vacuity control

In the same `g5h` environment, run a separate valid S1 control through the same instrumented routing/composition path with no V25 obligation. Require one Harness send, one fresh T1 admission, one T2 commit, one G5 execution, and a +1 `step_receipts` delta.

This control proves that the recovery lane's zero counters are not caused by an unavailable or incorrectly wired Harness/G5 stack. It need not misrepresent the S3 process tool as an S1 artifact.

## Recommendations

1. **Keep F17 OPEN / NOT VERIFIED until the composed `g5h` fixture exists and passes.** Static reachability and the existing 130-case GC-08 gate are insufficient for the complete predicate.
2. **Implement F17-A as test-only composition of existing production writers and recovery code.** No schema, worker, projector, T1/T2, or G5 product change is presently justified for the bounded case.
3. **Correct the status drift.** `docs/reviews/v29-g5h-r2-08-fix-status.md:13` and `docs/reviews/v29-g5h-r2-07-residual-ledger.md:29` should not cite the seeded non-opt-in crash lane as full F17 coverage; `docs/reviews/v29-g5h-r2-conformance.md:21,43` should drop the rejected schema rationale. These documents were not edited during this read-only investigation.
4. **Record real machine evidence:** candidate SHA, `g5h` migration profile, connection roles, pre/post snapshots, actual call counters, worker trail, process spawn delta, replay result, positive-control counts, and cleanup proof.
5. **Track broader issues separately:** automatic generic worker→V25-owner scheduling/composition, mixed-ready global recovery priority, and real model-call response-record production are not proved by F17-A.

## Preventive Measures

- Define every recovery fault by its producing authority, exact commit boundary, and consuming authority before choosing an injection point.
- Require production-writer positive fixtures in addition to direct-DML fact-shape tests.
- For cross-authority interruption tests, capture independent before/after snapshots and instrument method entry, not just final row counts.
- Make zero-execution claims non-vacuous by running a positive control on the same instrumented path.
- Keep fault IDs tied to reproducible tracked test entry points; documentation-only reclassification must not substitute for a new acceptance fixture.
- Treat component coverage, composed live recovery, independent acceptance, and production activation as separate evidence levels.

## Final Disposition

```text
F17_STATE_LEGAL                  = YES
REAL_V25_SETTLEMENT_WRITER       = PRESENT
REAL_CORDIS_PROJECTION_WRITER    = PRESENT
WORKER_RECOVERY_HANDOFF          = PRESENT
S1_T2_PRODUCES_F17_WINDOW        = NO
GENERIC_PRODUCTION_BRIDGE        = NOT ESTABLISHED; SEPARATE SCOPE
COMPOSED_G5H_F17_FIXTURE         = ABSENT
EXISTING_COVERED_BY_TEST_CLAIM   = NOT SUPPORTED
F17                              = OPEN / NOT VERIFIED
FULL_R2_PASS                     = WITHHELD
PRODUCTION_ACTIVATION            = NOT AUTHORIZED
```
