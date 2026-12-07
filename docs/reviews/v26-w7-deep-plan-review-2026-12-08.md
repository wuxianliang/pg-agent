# v26 W7 Deep Plan Independent Review

日期：2026-12-08

Reviewed baseline: `docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md`

- SHA-256 verified: `791e9ed13e606316e242b96be4260502a6c1c575883d427b189eb168dd618a4a`
- Length verified: 317 lines
- Review type: PLAN review only
- Actions not performed: no plan/source modification, no `v26/w7` creation, no gate/test run, no staging, no commit, no push

## Verdict

**FAIL**

Automatic Orchestrate **must not** proceed under this exact baseline. The blocking defects below are in the plan's core replay/evidence contracts and must be corrected in the plan, then independently re-reviewed before any Orchestrate launch.

## Blocking findings

### B1 — Replay is not specified as self-contained receipt + envelope replay

The master W7 gate requires that replay be reproducible **only from receipt + envelope**: `重放只凭 receipt + envelope 可复现` (`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:182-183`). The W7 plan itself repeats self-contained replay as a deliverable (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:17`) and as part of its conclusion (`:315`).

The plan's actual data/replay semantics do not establish that boundary:

- replay consumes `receipt + envelope + pin/contract/artifact 身份` (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:128`);
- `w7_fiber_pin` is a separate scratch table (`:134`);
- `w7_replay` is derived from `receipt + envelope + pin` (`:137`), with no statement that all pin/contract/artifact identity needed for replay is committed inside the receipt/envelope payload.

As written, an implementation may consult the current `w7_fiber_pin` row or external artifact/pin state during replay. That would not satisfy the master gate's “only receipt + envelope” requirement, and the plan does not define a narrower self-contained alternative.

**Minimal correction:** amend the plan to state explicitly that the committed receipt/envelope contains every pin, contract, artifact, input, output, and generation identity required for replay, and that `w7_replay` consumes only those committed receipt/envelope bytes/fields—not the current `w7_fiber_pin` row, artifact registry, or other mutable/external state. If external pin state is intentionally required, that is a master-plan scope conflict and must be explicitly adjudicated rather than silently weakened.

### B2 — P3 includes inverse-ledger/inverse-replay scope with no positive evidence model or matrix coverage

P3 is named `pin/权威写/逆账本` and its adversarial vector includes `逆回放越权` (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:70`). W5 is also described as reusable for `pin/retirement/inverse` test patterns (`:79`).

However, the plan defines no inverse-ledger or inverse-replay semantics:

- the scratch schema has only `w7_fiber_pin`, `w7_effect`, `w7_receipt`, and `w7_replay` (`:134-137`);
- the execution model covers effect, receipt, and replay but no inverse object, inverse ordering, inverse authority, or inverse authorization boundary (`:126-128`);
- the 44-case matrix categories cover pin, ledger/replay, freshness, CLI, and writer controls, but no inverse-ledger or inverse-replay case family (`:173-178`);
- P3's pass condition mentions forged rejection, no bypass write, and no duplicate replay effect, but no inverse-specific positive or adversarial pass condition (`:70`).

This leaves a required adversarial dimension unimplementable or invites the implementer to invent production-like inverse semantics inside a spike that expressly does not deliver production catalog/executor/trust-chain semantics (`:21`). It also means P3 does not have matched positive and adversarial evidence for all of its stated scope.

**Minimal correction:** either (preferred, because inverse semantics are outside the stated W7 question) remove `逆账本` and `逆回放越权` from W7/P3 scope and state that W4/W5 inverse evidence is only background and not a W7 claim, or explicitly add a scratch-only inverse model, authority boundary, positive cases, adversarial cases, and matrix counts. Do not leave the inverse dimension implied.

### B3 — The green handoff cannot truthfully contain `w7_created=false`

The plan requires a green handoff at `v26/w7/handoff/<run-id>.json` recording `w7_created=false` (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:248`). Yet the same plan's first deliverable is a new `v26/w7/` spike (`:15`), and the handoff path itself is inside `v26/w7` (`:248`).

The copied field had a different meaning in the offline integration spike: its plan used `w7_created=false` because integration green did not authorize or create W7 (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:492`), and the independent integration review confirmed `No v26/w7 directory exists` (`docs/reviews/v26-integration-observation-spike-remediation-review-2026-12-07.md:60`). Carrying that field unchanged into W7 makes the W7 handoff assert a false or undefined fact.

**Minimal correction:** remove `w7_created=false` from the W7 handoff contract, or replace it with an explicitly defined truthful field such as `w7_release_created=false` or `production_w7_created=false`. If a downstream-authorization flag is required, define its exact semantics in the W7 handoff schema rather than copying the integration field.

## Checklist resolution

1. **Invoke adjudication: no blocking finding.** The plan explicitly identifies the conflict: the master plan says nested `invoke` (`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:182`), while integration debt says exploratory W7 does not use host-import nesting (`v26/integration-debt.md:47-49`). It openly resolves `invoke` as a host-mediated spike composition operation rather than silently treating it as a guest import (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:34-48`). The engine design confirms real guest→host→guest nesting is a P1-gated physical path (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:62-66`).
2. **Host-mediated composition scope: no blocking finding as a spike claim.** The plan says what it can prove and explicitly denies guest-initiated cross-body calls, host-import authorization context, capability propagation, callback firewalling, and nested/reentry/threaded safety (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:52-60`).
3. **P1-P4 evidence: blocked by B2.** P1, P2, and P4 have recognizable positive/adversarial evidence, but P3's stated inverse dimension lacks matched positive evidence and matrix coverage.
4. **W3 dependency validity: no blocking finding.** The plan correctly treats the W3 gate-defect review as invalidating W3 green as evidence, not as proof of fabricated evidence; compare `docs/reviews/v26-w3-gate-defects-2026-12-05.md:12-22` with the W7 fail-closed revalidation rules at `docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:84-91`.
5. **Pin/effect/receipt/replay authority: blocked by B1.** The plan does require one effect write path, exactly one effect/receipt on success, no replay re-execution or duplicate effect, no contract upgrade, and unknown-no-retry stop behavior (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:126-128`, `:165`, `:185-186`, `:293`, `:303-310`), but replay self-containment is defective.
6. **Gap dispositions: no blocking finding.** `W6-MISS-02..09` and `V26-INT-MISS-01..05` are all carried or advanced only spike-only, and the plan says they must not become pass-by-citation (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:196-210`). This is consistent with the integration ledger's open meanings (`docs/reviews/v26-integration-deviation-ledger-2026-12-07.md:14-18`).
7. **Lane write scopes: no blocking finding.** Lane write domains are disjoint, W2-W6/contracts/designs/root manifests are read-only, unrelated dirty files are excluded, and evidence/handoff creation is reserved to the authoritative gate (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:216-227`, `:280-284`).
8. **Gate/evidence/closeout contract: blocked by B3.** The plan otherwise names one authoritative command, a spike-only token, run-scoped `O_EXCL` evidence, green-only handoff, exact source/run review, read-only closeout, per-path audit, one non-amend commit, non-force push, and red/crash stop (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:231-250`, `:274-284`, `:288-297`).
9. **Degraded Deep Plan disclosure: no blocking finding.** The degraded path is explicit and says it is not an Oracle verdict (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:5`).
10. **Scope/authority for automatic Orchestrate: blocked only by B1-B3.** I found no separate need for owner review beyond those corrections; however, because the corrections alter core gate/evidence semantics, the amended plan requires fresh independent review before automatic Orchestrate.

## Required minimal correction set

1. Make replay genuinely self-contained from committed receipt + envelope, or explicitly adjudicate any departure from the master gate.
2. Remove inverse-ledger/inverse-replay from W7 scope or fully specify and matrix-cover it as scratch-only semantics.
3. Remove or correctly redefine the copied `w7_created=false` handoff field.

After those minimal corrections, recompute the plan hash and submit the amended plan for a fresh independent review. Automatic Orchestrate is not authorized by this review.

**Verdict: FAIL**

Review file: `docs/reviews/v26-w7-deep-plan-review-2026-12-08.md`
