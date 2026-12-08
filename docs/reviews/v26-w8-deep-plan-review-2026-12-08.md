# v26 W8 Deep Plan Independent Review

日期：2026-12-08 · Review 类型：**PLAN review only**

## Exact baseline reviewed

- Plan: [v26-w8-crash-matrix-plan-2026-12-08.md](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md>)
- SHA-256 independently verified: `dad442a3ce3d39cb4930d93600ed2b81047fb748812a820751f17acb4cb5f7ff`
- Length independently verified: **487 lines**
- I did not author this plan. I modified no plan, source, evidence, or handoff; created no `v26/w8`; ran no gate, database operation, test, or evidence-producing command. This review file is the only file written.

## Verdict

**FAIL**

Automatic Orchestrate **may not proceed** on this exact baseline. Five source-backed blocking findings remain: the required pre-dispatch backend-crash window is absent; retirement prefix direction contradicts the inherited LIFO contract; the required same-key/different-hash reconciliation vector is absent; the proposed retirement/reconcile transactions omit the contract's first authority lock; and the registry does not define the required per-window evidence/missing contract. These are correctable within W8's existing spike scope and do not require a contract upgrade or production work.

## Source basis checked

I read the complete W8 plan and the following relevant authorities/inputs:

- master P5/minimum-evidence/W8 scope and workflow: [v26-exploratory-validation-plan-2026-12-05.md](<docs/plans/v26-exploratory-validation-plan-2026-12-05.md>) §§1, 3, 5 (W8), 6;
- W1 P5 recovery facts, required common fields, W8-01..04 vectors, and W8 design questions: [v26-w1-feasibility-design-plan-2026-12-05.md](<docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md>) §§3.1, 3.4, 3.6–3.7, 3.9;
- transaction-boundary v0 draft: [transaction-boundary-v1.md](<v26/contracts/transaction-boundary-v1.md>) TB1.2, TB1.14–TB1.17, TB2.1–TB2.3, TB3.1, TB4.2–TB4.15;
- owner-decision overlay: [transaction-boundary-v1-owner-decisions-2026-12-05.md](<v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md>) OD-GEN-1..4, OD-Z5-2, OD-Z5-3, OD-Z5-6, OD-Z5-8;
- W3 gate-defect record: [v26-w3-gate-defects-2026-12-05.md](<docs/reviews/v26-w3-gate-defects-2026-12-05.md>), especially DEF-W3-R01/R03/R04;
- W5 final plan, README, conformance matrix, deviation ledger, and exact run-scoped handoff: [v26-w5-retirement-inverse-plan-2026-12-06.md](<docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md>), [README.md](<v26/w5/README.md>), [conformance matrix](<docs/reviews/v26-w5-conformance-matrix-2026-12-06.md>), [deviation ledger](<docs/reviews/v26-w5-deviation-ledger-2026-12-06.md>), [w5-to-w7.json](<v26/w5/handoff/w5-20261206T055651Z-62778x419000/w5-to-w7.json>);
- W7 final plan/README/final review and the cited source boundaries: [v26-w7-e2e-fiber-chain-plan-2026-12-08.md](<docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md>), [README.md](<v26/w7/README.md>), [final review](<docs/reviews/v26-w7-final-review-2026-12-08.md>), [w7.sql](<v26/w7/sql/w7.sql>), [run_checks.py](<v26/w7/run_checks.py>), [chain.rs](<v26/w7/src/chain.rs>);
- integration debt and open-gap ledger: [integration-debt.md](<v26/integration-debt.md>) and [v26-integration-deviation-ledger-2026-12-07.md](<docs/reviews/v26-integration-deviation-ledger-2026-12-07.md>).

## Blocking findings

### B1 — Required pre-dispatch crash window is missing

**Plan references.** The registry begins with a post-insert/pre-COMMIT execution kill in [W8W-01](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L324-L329>) and a post-commit/pre-retirement kill in [W8W-05](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L349-L352>). No W8W entry defines a compensation **pre-dispatch** backend crash. [W8W-11](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L383-L386>) kills an external host process, not a PostgreSQL backend, and is expressly supplementary.

**Why blocking.** The inherited transaction contract makes committed `DISPATCHED` the durable authorization boundary before any external send ([TB1.17](<v26/contracts/transaction-boundary-v1.md#L213>)). W5 already defines a distinct pre-dispatch crash cell: crash after PLANNED/CLAIMED but before DISPATCHED commit, with no send and same-attempt resume only after revalidation ([W5 plan §9.1](<docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md#L223>); [handoff evidence map](<v26/w5/handoff/w5-20261206T055651Z-62778x419000/w5-to-w7.json#L41>)). Execution pre-commit, post-commit, and host-process death do not cover that state boundary. The current W8 matrix therefore cannot support the requested complete crash-window registry or prove that recovery does not turn a not-yet-authorized dispatch into a new send.

**Minimal correction.** Add a dedicated pre-dispatch W8 window with a real W8 SQL backend as kill target. Bind it to durable PLANNED/CLAIMED state before DISPATCHED commit, assert zero send/zero external effect, preserve the original intent identity, and permit same-attempt continuation only after lock/revalidation; otherwise block. Add the necessary scratch intent/control rows and fixture provenance, or explicitly mark the window missing and make the gate red. Do not count W8W-11 as coverage.

### B2 — Retirement prefix direction is reversed relative to the inherited contract

**Plan references.** The schema comment says retirement consumes `seq ASC` and that `seq DESC` affects only compensation dispatch order ([§3.2](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L186-L197>)); the prefix rule is also explicitly monotonic/ascending ([§3.2](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L227-L232>)). The driver selects `<next>` without defining the order, and W8W-06 says to consume the first `k` entries and then kill entry `k+1` ([§3.3](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L253-L265>); [W8W-06](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L354-L359>)).

**Why blocking.** The authoritative contract requires the sealed inverse execution order to be `seq DESC`, with the legal consumed set exactly the first `k` entries of that descending sequence and the next entry `x[k+1]` ([TB4.9](<v26/contracts/transaction-boundary-v1.md#L337-L364>)). W1 requires the same descending export and prefix recomputation ([W1 §3.4/§3.6](<docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md#L116-L125>), [:152–157](<docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md#L152-L157>)). An ascending first-`k` ledger is a different state machine. A green W8 run under the current wording would not validate the inherited retirement prefix contract and could reward recovery from the wrong next inverse.

**Minimal correction.** Keep forward inverse allocation in program order if desired, but define sealed retirement selection and prefix recomputation explicitly over `ORDER BY seq DESC`. For each `k=0..n`, assert consumed identities are the descending prefix, the next inverse is `x[k+1]`, and the remaining suffix is pending. Update W8W-06/W8W-07 and the duplicate-consumption probe accordingly. If an ascending spike-only ordering is intentional instead, explicitly register the divergence and remove any claim of W5/TB4.9 alignment; that narrower alternative would not satisfy the inherited W8-03 prefix contract without an explicit scope decision.

### B3 — Same stable key with different hash has no rejection vector or decision

**Plan references.** The W8 P5 restatement covers adoption and unknown handling but not hash conflict ([§0.3](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L25-L29>)). The reconcile journal permits only `adopt_committed`, `not_committed_clean_retry`, and `unknown_blocked` ([§3.2](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L217-L224>)); reconciliation pseudocode has same-hash adoption, absent-row retry, and unknown, but no existing-row/different-hash branch ([§3.5](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L297-L309>)). W8W-02 likewise covers only committed/adopt and absent/clean-retry outcomes ([§4](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L331-L337>)).

**Why blocking.** W1's W8-02 explicitly requires querying both same-key/same-hash and same-key/different-hash, with the latter rejected and no new effect ([W1 §3.7 W8-02](<docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md#L232-L239>)). The contract requires `idempotency_conflict` with no new facts ([TB4.3/TB4.5](<v26/contracts/transaction-boundary-v1.md#L274-L308>)). A uniqueness constraint may reject a second insert, but that is not the required stable-identity reconciliation decision and does not prove zero side effects before rejection. This is also a material replay-divergence adversary, not merely an optional negative.

**Minimal correction.** Add a W8-02 conflict variant with an already committed `step_key` and a different immutable input/envelope hash. Require a typed `idempotency_conflict`/equivalent rejection, no effect/receipt/inverse/progress delta, and no retry. Either add that decision to the journal vocabulary or persist a separate typed rejection record, and include the case in the P5 coverage matrix.

### B4 — Retirement and reconciliation omit the contract's first authority lock

**Plan references.** W8 correctly records W5's authority-first lock order in its baseline ([§1.3](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L49-L56>)), but the proposed retirement transaction starts with `Episode FOR UPDATE` and then locks the inverse, with no `CordisAuthority` lock ([§3.3](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L253-L265>)). Reconcile likewise starts directly with `w8_effect ... FOR UPDATE` ([§3.5](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L297-L305>)). The schema contains no authority row/table ([§3.2](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L140-L225>)).

**Why blocking.** `RetirementTx`, `ReconcileTx`, and final `LifecycleTx(L-Unload)` lock the relevant authority before durable identity inspection or state mutation ([transaction tree](<v26/contracts/transaction-boundary-v1.md#L142-L163>); [TB4.5 algorithm](<v26/contracts/transaction-boundary-v1.md#L282-L308>)). The owner overlay also requires authority and episode locks for every consumption/settle/reconcile/close ([OD-Z5-3.3](<v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md#L72-L80>)). The current design is therefore not the W5-aligned transaction model it claims to instantiate. Row-level `FOR UPDATE` on an effect/inverse is not a substitute for the required authority serialization point.

**Minimal correction.** Add a scratch authority row and make `Authority FOR UPDATE` the first lock in retirement, reconcile, and close transactions, followed by episode and inverse/target locks in canonical order. Record the lock order and post-lock reread as runtime evidence. Alternatively, explicitly narrow W8's claim to crash atomicity in a deliberately simplified single-writer fixture and state that authority-lock conformance is not tested; do not describe the simplified driver as W5/contract-aligned. The first option is preferable and remains spike-only.

### B5 — Registry entries do not define the required per-window contract

**Plan references.** Section 4 claims each window has injection point, preconditions, row state, recovery, evidence, and criteria ([§4 heading](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L320-L322>)). In fact, several entries omit explicit preconditions, complete expected PG row state, a recovery procedure, or per-window missing criteria. Examples:

- [W8W-03](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L339-L342>) gives injection and an adoption verdict, but not the full expected effect/receipt/inverse/episode row state or an explicit recovery sequence.
- [W8W-08](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L367-L370>) has similar omissions for the retirement row state and exact allowed journal/progress delta.
- [W8W-10](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L378-L381>) defines the atomicity assertion but no recovery/reissue procedure or required post-recovery row multiset.
- [W8W-11](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L383-L386>) has no explicit preconditions, expected PG row state, preservation/recovery evidence contract, or PASS/missing criterion beyond `not_backend_kill=true`.
- [W8W-09](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L372-L376>) mixes an injected observer error with a fixture “snapshot incomplete” flag but does not say which is runtime-produced, which is fixture-constructed, how a durable debt/journal row is written when the observer cannot export, or what exact missing outcome is required.

The common fields at lines 322 and the global provenance requirement at lines 88/476 are useful, but they do not supply each window's baseline preconditions, expected row transitions, recovery operation, or cell-specific missing rule. Section 6.4 supplies only aggregate miss classifications ([§6.4](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L425-L427>)), not the requested per-window pass/fail/missing contract.

**Why blocking.** Without those bindings, two implementations can exercise materially different states or recovery actions while emitting the same common field names and passing the same aggregate counts. In particular, W8W-09 can confuse a fixture-controlled visibility failure with a runtime observer failure, and W8W-11 can become an unscored supplementary run. That undermines both independent review and the P5 minimum-evidence rule.

**Minimal correction.** Give every W8W entry an explicit seven-part record: (1) injection point and target, (2) preconditions/baseline rows, (3) runtime-produced versus fixture-constructed facts, (4) expected PG row state including all affected tables and allowed audit-only deltas, (5) recovery procedure, (6) observable evidence references, and (7) PASS, valid FAIL/falsification, and missing/incomplete criteria. Include the common W1 fields by reference rather than duplicating them. Require the case evaluator to reject a missing field as incomplete/missing, and make W8W-11 explicitly supplementary/non-P5 in the matrix accounting.

## Requested checklist disposition

| # | Area | Result | Evidence / disposition |
|---|---|---|---|
| 1 | Crash-window registry precision and coverage | **FAIL** | Pre-commit, COMMIT in-flight, post-commit/pre-retire, `k=0..n`, close, logical response loss, unknown retention, half-write, and supplementary host kill are present. The required pre-dispatch backend window is absent (B1). |
| 2 | Per-window injection/preconditions/provenance/rows/recovery/evidence/criteria | **FAIL** | Common fields and global provenance help, but the registry is not complete per window (B5). |
| 3 | P5 positive/adversarial vectors | **FAIL** | Duplicate effect, lost receipt/inverse, unknown retry, half-write, and crash residue have named positive/adversarial coverage. Replay divergence is incomplete because same-key/different-hash rejection is absent (B3). Prefix adversaries also use the wrong inherited order (B2). |
| 4 | Real backend target and honest wasm disclaimer | **PASS** | [§2.2](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L85-L89>) and [§3.4](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L270-L280>) require a verified real PostgreSQL backend, process parentage/start identity, SIGKILL, connection loss, postmaster crash-recovery logs, and a fresh recovery connection. Host-process kill is supplementary and cannot count toward P5. [W8-MISS-01](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L445-L450>) honestly disclaims in-backend wasm crash behavior. |
| 5 | PG-row-only recovery; provenance; incomplete evidence preservation | **PASS with B4/B5 qualifications** | [§3.5](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L289-L309>) requires fresh-connection PG-row exports and forbids negative inference after incomplete export. [§3.6](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L311-L316>) and [§0.2](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L19-L23>) preserve incomplete/crashed runs without reuse or overwrite. However, the recovery transaction shape is not authority-first (B4), and per-window provenance/missing bindings are incomplete (B5). |
| 6 | Gap honesty | **PASS** | `V26-INT-MISS-04` is explicitly `partially_advanced_not_closed` ([§7.2](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L441-L443>)). `V26-INT-MISS-01/02/03/05` and `W6-MISS-02..09` remain carried open ([§7.1](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L435-L439>)); no pass-by-citation is allowed. W8's new limitations are also explicit. |
| 7 | Read-only history, path-exclusive lanes, forbidden dependencies | **PASS** | [§0.2](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L14-L23>) protects W2–W7/contracts/history and forbids provider/network/DuckDB/dependency install/upgrades. [§3.1](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L99-L134>) assigns disjoint W8 lane paths and coordinator-only integration. |
| 8 | Gate/evidence/review/closeout/commit/stop contract | **PASS with implementation obligations** | [§6](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L405-L431>) defines one authoritative command/token, fixed matrix counts, run-scoped `O_EXCL` evidence, green-only run-scoped handoff, protected-input hashes, independent review, and closeout. [§8](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L454-L464>) requires one authoritative gate, per-path audit, one non-amend commit/non-force push, and red/crash stop. Orchestrate must preserve these literally: narrow checks must remain non-authoritative, any red/crashed authoritative run stays incomplete and is not rerun/overwritten, and independent Review must bind the exact source hashes and run id. |
| 9 | Remaining genuine scope/authority blocker after PASS | **NOT REACHED** | This baseline is FAIL, so the automatic-Orchestrate condition is not satisfied. The five corrections above are technical plan corrections within the declared spike scope; none inherently requires production implementation, contract upgrade, network/provider access, or modification of W2–W7. |

## Required correction set before re-review

1. Add the real-backend pre-dispatch window and its durable intent/no-send/same-attempt evidence (B1).
2. Correct retirement selection and prefix recomputation to the inherited `seq DESC` state machine, or explicitly obtain a scope decision for a narrowed non-contract-aligned spike (B2).
3. Add same-key/different-hash conflict rejection with zero authoritative delta (B3).
4. Make retirement/reconcile/close authority-first, or narrowly and explicitly disclaim contract-lock conformance (B4).
5. Complete the seven-part registry contract for every W8W entry, including supplementary host-kill accounting and per-cell missing rules (B5).

Re-review must verify the amended plan's new exact SHA-256 and line count. No implementation or gate run is needed to establish plan readiness.

**Final verdict: FAIL**

Review file: [v26-w8-deep-plan-review-2026-12-08.md](<docs/reviews/v26-w8-deep-plan-review-2026-12-08.md>)
