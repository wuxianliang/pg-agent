# v26 W8 Amended Deep Plan Independent Review

日期：2026-12-08 · Review 类型：**PLAN review only**

## Exact baseline reviewed

- Plan: [v26-w8-crash-matrix-plan-2026-12-08.md](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md>)
- SHA-256 independently verified: `43ca2107550c62bcd68b203ea667e4569f0f476c966549c5a2dc1240d799f17b`
- Length independently verified: **644 lines**
- Baseline-stability note: the requested hash/length matched at initial verification. During final verification, the plan changed concurrently to SHA-256 `5ab34ba14e35e3b4e864e6926baf3301cb7af419803138db541af5c6408fad27`, **646 lines**. This verdict is bound only to the requested `43ca2107…`/644-line baseline; the concurrently changed baseline requires its own exact re-review.
- Prior review: [v26-w8-deep-plan-review-2026-12-08.md](<docs/reviews/v26-w8-deep-plan-review-2026-12-08.md>) — FAIL, B1–B5.

I did not author the plan. I modified no plan, source, evidence, or handoff; created no `v26/w8`; ran no gate, database operation, test, or evidence-producing command. This review file is the only file written.

## Verdict

**FAIL**

Automatic Orchestrate **may not proceed** on this exact baseline. B1, B3, and B4 are closed. B2 is only partially corrected: the terminal `k=n` point is covered by W8W-07, but W8W-06 still registers an impossible `k=n` pre-commit consumption of `x[n+1]`. B5's seven-part structure and evaluator are present, but several registry entries still contain non-concrete baselines or omit required allowed audit/final-row deltas. These are plan-level contradictions that would make the fixed case registry and evidence evaluator ambiguous or unimplementable.

## Source basis checked

- Master P5/minimum-evidence/W8 scope and workflow: [v26-exploratory-validation-plan-2026-12-05.md](<docs/plans/v26-exploratory-validation-plan-2026-12-05.md>) §§1, 3, 5 (W8), 6.
- W1 P5 recovery facts, common evidence fields, and W8-01..04 vectors: [v26-w1-feasibility-design-plan-2026-12-05.md](<docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md>) §§3.4, 3.6–3.7, 3.9.
- Transaction contract: [transaction-boundary-v1.md](<v26/contracts/transaction-boundary-v1.md>) TB1.14–TB1.17, TB2.1–TB2.3, TB3.1, TB4.3–TB4.10 and the transaction tree.
- Owner overlay: [transaction-boundary-v1-owner-decisions-2026-12-05.md](<v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md>) OD-Z5-2, OD-Z5-3.3, OD-Z5-6, OD-Z5-8.
- W5 pre-dispatch requirement and compensation cells: [v26-w5-retirement-inverse-plan-2026-12-06.md](<docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md>) §9.1, especially W5-CS-10; [w5-to-w7.json](<v26/w5/handoff/w5-20261206T055651Z-62778x419000/w5-to-w7.json#L41>).
- W5 authority-first implementation/assertion: [030_retirement.sql](<v26/w5/sql/030_retirement.sql#L1-L5>) and [assertions.py](<v26/w5/lane_c/assertions.py#L104-L108>).
- Integration open-gap meanings: [v26-integration-deviation-ledger-2026-12-07.md](<docs/reviews/v26-integration-deviation-ledger-2026-12-07.md#L10-L18>).
- W7 reviewed baseline and architecture boundary: [v26-w7-final-review-2026-12-08.md](<docs/reviews/v26-w7-final-review-2026-12-08.md#L5-L22>) and [run_checks.py](<v26/w7/run_checks.py#L506-L519>).

## Prior blocker disposition

### B1 — CLOSED: dedicated real-backend pre-dispatch crash window

- W8W-00 is a dedicated real scratch-backend SIGKILL inside tx-c after durable PLANNED/CLAIMED and before DISPATCHED COMMIT ([plan:397–405](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L397-L405>)). The baseline requires committed `planned`→`claimed`, the two control-journal rows, pending `x[1]`, prefix 0, and send counter 0.
- The expected crash state preserves the original intent as `claimed`, keeps `outbound_digest=NULL`, adds no `control_dispatched`, and permits no send ([plan:402](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L402>)). Continuation must take authority first, then episode/inverse/intent locks, reread all identity/fence/control-chain digests, and reuse the same `intent_id`/`execution_id`/`attempt`; only then may committed DISPATCHED authorize one send ([plan:403–405](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L403-L405>)).
- W8W-00B supplies the required failed-revalidation adversary: the continuation blocks with zero send, zero new attempt, and no inverse/progress transition ([plan:407–415](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L407-L415>)).
- W8W-11 is explicitly a host-process kill, `p5_accounting=excluded`, and cannot satisfy P5 minimum evidence ([plan:528–536](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L528-L536>), [plan:552](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L552>)). This matches TB1.17's committed-DISPATCHED-before-send boundary ([TB1.17](<v26/contracts/transaction-boundary-v1.md#L213>)) and W5-CS-10 ([W5 plan:223](<docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md#L223>)).

### B2 — NOT CLOSED: terminal prefix point is contradictory in W8W-06

**Plan references.** W8W-06 is titled and indexed as `k=0…n`, then defines the injection for `k ∈ {0,1,2,3}` as killing the transaction that consumes `x[k+1]`; its expected state also requires `x[k+1]` to remain pending ([plan:477–486](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L477-L486>)). Evidence IDs are `W8W-06-k{0..3}.json`. The fixed registry again says the window matrix expands `k=0…n` ([plan:570](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L570>)), and the P5 table claims `k=0…n` pointwise coverage ([plan:549–551](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L549-L551>)).

**Why blocking.** For `n=3`, W8W-06 at `k=3` requires consuming `x[4]` and expects `seq(n−k)=seq(0)` to be pending. No such inverse exists. The inherited contract explicitly distinguishes `Pk` for `k<n` from `Pn`, whose output is `CLOSE_OR_CONFIRM_L_UNLOAD`, and states that crash points are classified by `k=0…n` with that terminal output ([TB4.9–TB4.10](<v26/contracts/transaction-boundary-v1.md#L341-L376>)). W8W-07 does cover the terminal close window ([plan:488–496](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L488-L496>)), but W8W-06's title, injection, expected row state, evidence IDs, and registry expansion still contradict it. An implementer cannot satisfy both W8W-06-k3 and W8W-07 as written.

**Minimal correction.** Define W8W-06 as the pre-commit consumption matrix for `k=0..n−1` only, with next `x[k+1]` and pending suffix. Define W8W-07 as the `k=n` terminal prefix matrix, asserting the full descending consumed set, empty pending suffix, and `CLOSE_OR_CONFIRM_L_UNLOAD`/close reissue. Update the W8W-06 evidence ID range, family counts, registry expansion, and P5 table so the union is exactly `k=0..n` without an `x[n+1]` case.

### B3 — CLOSED: typed same-key/different-hash conflict

- The reconcile journal vocabulary now includes `idempotency_conflict` and stores both hashes in `basis_json` ([plan:260–269](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L260-L269>)).
- The reconcile algorithm has an explicit same-key/different-hash branch requiring typed rejection, zero effect/receipt/inverse/progress delta, and no retry ([plan:362–377](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L362-L377>)).
- W8W-02C is a required deterministic W8-02 variant with a committed different-hash baseline, exactly one conflict journal row, no new attempt, and all-table pre/post equality except that journal ([plan:437–445](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L437-L445>)).
- The P5 matrix includes W8W-02C for duplicate-effect and replay/rebuild-divergence adversaries ([plan:542–552](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L542-L552>)). This satisfies W1 W8-02 ([W1:235](<docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md#L235>)) and TB4.3/TB4.5 ([TB4.3–TB4.5](<v26/contracts/transaction-boundary-v1.md#L274-L308>)).

### B4 — CLOSED: scratch authority row and authority-first lock discipline

- The schema now contains `w8_authority` with `authority_digest` and `current_fencing_token` ([plan:151–157](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L151-L157>)).
- The global lock contract makes authority `FOR UPDATE` the first lock for execution, retirement, dispatch, settle, reconcile, and close, followed by episode, target inverse, and ascending target/intent/debt keys; every transaction must reread authority/fence/episode/target state after locking ([plan:279–290](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L279-L290>)).
- The execution, retirement, dispatch, close, and reconcile transaction sketches all instantiate that order ([plan:294–338](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L294-L338>), [plan:362–374](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L362-L374>)). The pre-dispatch continuation and blocked variant also require it ([plan:403–415](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L403-L415>)).
- Runtime lock order and post-lock reread results are mandatory evidence, including `lock_order_json` on retirement/reconcile journals ([plan:225](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L225>), [plan:267](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L267>), [plan:290](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L290>)). This matches the transaction tree, TB2.2, and OD-Z5-3.3 ([transaction tree](<v26/contracts/transaction-boundary-v1.md#L142-L163>), [TB2.2](<v26/contracts/transaction-boundary-v1.md#L236>), [OD-Z5-3.3](<v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md#L78>)).

### B5 — NOT CLOSED: seven-part shape exists, but required row contracts remain incomplete

The amendment does add the seven-part format, requires missing fields to become incomplete, and strengthens the evaluator to reject missing, empty, or placeholder fields ([plan:389–395](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L389-L395>), [plan:568–570](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L568-L570>)). Every W8W heading has seven numbered bullets. However, the following entries still do not meet the prior B5 correction's requirement for concrete baseline rows, expected all-affected-table state, and allowed audit deltas:

1. **W8W-04 omits the reconcile journal delta that its own recovery requires.** Its expected-row bullet allows only the retry's complete row set ([plan:457–465](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L457-L465>), especially line 462), while its recovery requires `reconcile → not_committed → attempt+1 retry` (line 463). The reconcile pseudocode unconditionally inserts `w8_reconcile_journal` ([plan:373–374](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L373-L374>)). As written, the required recovery action creates a row not listed among allowed deltas.
2. **W8W-09 does not freeze its baseline or debt cardinality.** The precondition is “W8W-02-style unknown outcome **or any committed row set**” ([plan:508–516](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L508-L516>), line 511), and the allowed audit delta says compensation debt is written “**as appropriate**” (line 515). Those are alternatives/placeholders, not the concrete per-subvector baseline and exact row cardinality required by the prior B5 correction and by the amended evaluator's no-placeholder rule.
3. **W8W-10 specifies the crash-state atomicity but not the complete allowed post-recovery delta/final multiset.** It requires all-or-nothing after crash and later says reconcile may retry or adopt with final exactly-once ([plan:518–526](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L518-L526>)), but its expected-row bullet does not enumerate the reconcile-journal row or the final effect/receipt/inverse/episode state for each midpoint and outcome.
4. **W8W-11 still uses a placeholder baseline.** “Any committed row set” ([plan:528–536](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L528-L536>), line 533) does not identify the fixed fixture/row multiset whose zero drift is to be checked. Supplementary/non-P5 accounting is correctly explicit, but the plan itself says even supplementary cases must have complete seven-part records.

**Minimal correction.** For W8W-04, W8W-09a/b, W8W-10-m1..m3, and W8W-11, replace generic/alternative baselines with exact fixture/case references and per-table expected counts/identities. Explicitly enumerate every allowed audit-only row: the exact reconcile decision/journal cardinality, whether a compensation-debt row is required or forbidden in each subvector, and the final post-recovery authoritative row multiset. Keep the existing seven-part evaluator and W8W-11 exclusion unchanged.

## Other required checks

| Area | Result | Evidence / disposition |
|---|---|---|
| Real backend target and honest W8-MISS-01 | **PASS** | The plan targets a verified real scratch PostgreSQL backend, checks PID/ppid/start identity/`pg_stat_activity`, requires connection loss and postmaster crash-recovery logs, and uses a fresh recovery connection ([plan:340–352](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L340-L352>)). It expressly disclaims in-backend wasm execution and keeps host kill supplementary ([plan:90–95](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L90-L95>), [plan:598](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L598>)). |
| PG-row-only recovery | **PASS** | Independent fresh-connection exports cover all 11 tables; negative inference requires complete retention/export evidence, otherwise `unknown` ([plan:354–360](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L354-L360>)). W8W-03/W8W-08 require reconciliation from PG rows rather than discarded responses ([plan:447–455](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L447-L455>), [plan:498–506](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L498-L506>)). |
| Incomplete evidence preservation | **PASS** | Run-scoped `O_EXCL` evidence, no overwrite/unlink/symlink following, immediate crash-pod writes, log-copy-before-cleanup, and INCOMPLETE on writer failure are required ([plan:380–385](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L380-L385>)). Prior evidence and run IDs are protected ([plan:25](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L25>)). |
| V26-INT-MISS-04 and other gaps | **PASS** | `V26-INT-MISS-04` remains `partially_advanced_not_closed`; transactional multi-file complete-summary and harness-crash completeness are expressly not implemented ([plan:592–594](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L592-L594>)). `V26-INT-MISS-01/02/03/05` and `W6-MISS-02..09` remain carried open with pass-by-citation forbidden ([plan:588–590](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L588-L590>)). W8-MISS-01..04 are explicit ([plan:596–601](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L596-L601>)). |
| W2–W7 read-only and path exclusivity | **PASS** | W2–W7 source/history/evidence are read-only; new files are confined to `v26/w8/`; lane write sets are disjoint and coordinator-only integration is explicit ([plan:16–25](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L16-L25>), [plan:105–142](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L105-L142>). Protected-input hashes are required ([plan:580–582](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L580-L582>)). |
| Gate/closeout/commit discipline | **PASS with B2/B5 corrections required** | One authoritative command/token, red/no-token/no-handoff behavior, fixed family counts, explicit miss counting, green-only run-scoped handoff, independent review before closeout, per-path single commit, no amend/force push, and stop on red/crash are defined ([plan:556–582](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L556-L582>), [plan:605–615](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L605-L615>)). The B2/B5 registry defects must be corrected before those controls can be implemented unambiguously. |
| No production/network/DuckDB/dependency install | **PASS** | Production/release/C1/C4/P0/P1/A11b, provider/network, DuckDB, dependency installation, and PG/wasmtime upgrades are expressly unauthorized ([plan:16–25](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L16-L25>)). The authoritative command uses `uv run --frozen --no-sync` ([plan:560–566](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L560-L566>)). |

## Required correction set before re-review

1. **B2:** Split the prefix registry into W8W-06 `k=0..n−1` pre-commit consumption points and W8W-07 `k=n` terminal close/confirm point; remove every `x[n+1]`/`seq(0)` expectation and update evidence IDs, family counts, and P5 accounting.
2. **B5:** Freeze W8W-04, W8W-09a/b, W8W-10-m1..m3, and W8W-11 baselines and enumerate all allowed audit-only rows and final post-recovery authoritative row multisets. Replace “any committed row set” and “as appropriate” with exact fixture references and cardinalities.

No production work, contract upgrade, network/provider access, dependency change, or W2–W7 modification is needed for these corrections. Re-review must bind the amended plan's new exact SHA-256 and line count. No implementation or gate run is needed to establish plan readiness.

**Final verdict: FAIL**

Review file: [v26-w8-amended-deep-plan-review-2026-12-08.md](<docs/reviews/v26-w8-amended-deep-plan-review-2026-12-08.md>)
