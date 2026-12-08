# v26 W8 Final Deep Plan Independent Review

日期：2026-12-08 · Review 类型：**PLAN review only**

## Exact baseline reviewed

- Plan: [v26-w8-crash-matrix-plan-2026-12-08.md](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md>)
- Frozen SHA-256 independently verified: `ab5c39dd36f63d565eacd89efed2351aeb25be537645c59bfc440e27891e3246`
- Length independently verified: **649 lines**
- Baseline note: the delegation initially named `355da967cd6cbf53e61010062f58a9d015b1935e7141b4cfe1e79617d488c3d9` / 647 lines. That identity did not match the file on disk. The file changed while the first review pass was reading it; the writer subsequently froze the bytes and the lead explicitly rebound this review to `ab5c39dd…` / 649 lines. This verdict is bound only to that frozen baseline.
- Prior reviews: [v26-w8-deep-plan-review-2026-12-08.md](<docs/reviews/v26-w8-deep-plan-review-2026-12-08.md>) — FAIL, B1–B5; [v26-w8-amended-deep-plan-review-2026-12-08.md](<docs/reviews/v26-w8-amended-deep-plan-review-2026-12-08.md>) — FAIL, remaining B2/B5.

I did not author the plan. I modified no plan, source, evidence, or handoff; created no `v26/w8`; ran no gate, database operation, test, or evidence-producing command. This review file is the only file written.

## Verdict

**PASS**

All five prior blockers are closed on the frozen baseline. Automatic Orchestrate **may proceed** under the plan's spike-only authority and existing stop/closeout discipline. This PASS does not authorize production implementation or enablement, contract upgrade, C1/C4/P0/P1 closure, A11b, release creation, network/provider access, DuckDB, dependency installation, or modification of W2–W7.

## Source basis checked

- Master P5/W8 scope, minimum-evidence workflow, and stop budget: [v26-exploratory-validation-plan-2026-12-05.md](<docs/plans/v26-exploratory-validation-plan-2026-12-05.md#L185-L206>).
- W1 PG-row-only recovery, common fields, prefix coverage, and W8-01..04 vectors: [v26-w1-feasibility-design-plan-2026-12-05.md](<docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md#L139-L157>) and [W8 vectors](<docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md#L228-L239>).
- Transaction tree, authority-first reconciliation, dispatch boundary, idempotency conflict, and LIFO prefix/terminal rules: [transaction-boundary-v1.md](<v26/contracts/transaction-boundary-v1.md#L142-L163>), [TB1.17](<v26/contracts/transaction-boundary-v1.md#L213>), [TB2.2](<v26/contracts/transaction-boundary-v1.md#L236>), [TB4.3–TB4.10](<v26/contracts/transaction-boundary-v1.md#L278-L376>).
- Owner-required post-lock guard/debt rereads: [transaction-boundary-v1-owner-decisions-2026-12-05.md](<v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md#L72-L80>).
- W5 pre-dispatch same-attempt crash requirement: [v26-w5-retirement-inverse-plan-2026-12-06.md](<docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md#L214-L223>), especially W5-CS-10.
- Integration open-gap meanings: [v26-integration-deviation-ledger-2026-12-07.md](<docs/reviews/v26-integration-deviation-ledger-2026-12-07.md#L8-L18>).
- Reviewed W7 baseline and its architectural limits: [v26-w7-final-review-2026-12-08.md](<docs/reviews/v26-w7-final-review-2026-12-08.md#L5-L22>).

## Prior blocker disposition

### B1 — CLOSED: real-backend pre-dispatch crash and continuation

- W8W-00 kills the real scratch PostgreSQL backend inside tx-c after independent PLANNED and CLAIMED commits and before DISPATCHED COMMIT ([plan:400–408](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L400-L408>)). Its baseline has durable `planned`→`claimed`, both control rows, pending `x[1]`, prefix 0, and send counter 0.
- The crash expectation preserves the original intent as `claimed`, keeps `outbound_digest=NULL`, rolls back `control_dispatched`, and requires crash-window send delta 0 ([plan:405–408](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L405-L408>)).
- Continuation must lock authority first, then episode/inverse/intent, reread authority/fence/episode/intent/control-chain digests, and reuse the same `intent_id`/`execution_id`/`attempt`; only committed DISPATCHED authorizes exactly one send ([plan:406](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L406>)). W8W-00B requires blocked behavior after failed revalidation, with zero send/new attempt/state transition ([plan:410–418](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L410-L418>)).
- This matches TB1.17's committed-DISPATCHED-before-send boundary and W5-CS-10. W8W-11 is explicitly a host-process kill and is excluded from P5 accounting ([plan:531–539](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L531-L539>)).

### B2 — CLOSED: exact DESC prefix partition and terminal close

- W8W-06 now registers only `k=0..n-1`; for `n=3`, exactly `W8W-06-k0`, `-k1`, and `-k2`. Each kills pre-commit consumption of the existing `x[k+1]` and preserves the exact descending consumed prefix plus pending suffix ([plan:480–489](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L480-L489>)).
- W8W-07 owns `k=n=3`: full descending consumed set, empty pending suffix, selector output `CLOSE_OR_CONFIRM_L_UNLOAD`, then a separate pre-commit close kill and close reissue. It explicitly forbids further consumption or new retirement/control/debt/reconcile rows ([plan:491–499](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L491-L499>)).
- Evidence IDs, fixture pointers, per-cell counts, and the fixed registry agree: W8W-06=3, W8W-07=1, union exactly `k=0..n`; no terminal W8W-06 case or zero-length-suffix consumption is registered ([plan:571–573](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L571-L573>)). The P5 table states the same exact union ([plan:552](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L552>)). This matches TB4.9/TB4.10 and W1 W8-03.

### B3 — CLOSED: typed same-key/different-hash rejection

- The reconcile journal includes `idempotency_conflict` and stores both hashes in `basis_json` ([plan:261–269](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L261-L269>)).
- Reconcile explicitly rejects same key/different hash with zero effect/receipt/inverse/progress delta and no retry ([plan:365–380](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L365-L380>)).
- W8W-02C is a required deterministic variant: exactly one conflict journal row, both hashes, all-table pre/post equality except that journal, and no new attempt ([plan:440–448](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L440-L448>)). It is included in P5 duplicate-effect and replay-divergence coverage ([plan:547–552](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L547-L552>)). This satisfies TB4.3/TB4.5 and W1 W8-02.

### B4 — CLOSED: scratch authority row, canonical locks, and reread evidence

- `w8_authority` supplies the per-fiber serialization row with `authority_digest` and fencing token ([plan:151–157](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L151-L157>)).
- Every execution, retirement, dispatch authorization, settle, reconcile, and close transaction must take authority `FOR UPDATE` first, then episode, target inverse, and ascending remaining target/intent/debt keys. Post-lock reread and mismatch blocking are mandatory, and actual lock order/reread results must be persisted as runtime evidence ([plan:280–291](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L280-L291>)).
- Execution, retirement, dispatch, close, and reconcile sketches instantiate that order ([plan:293–341](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L293-L341>), [plan:367–377](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L367-L377>)); retirement/reconcile journals carry `lock_order_json` ([plan:220–228](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L220-L228>), [plan:263–269](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L263-L269>)). This matches the contract transaction tree, TB2.2, TB4.5, and OD-Z5-3.3.

### B5 — CLOSED: complete seven-part records and frozen row contracts

- Every W8W entry has explicit injection/target, baseline, provenance partition, expected PG rows/allowed audit deltas, recovery, evidence references, and PASS/valid-FAIL/missing criteria ([plan:392–539](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L392-L539>)). The evaluator must reject missing, empty, or placeholder fields as `incomplete`/missing evidence ([plan:571–573](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L571-L573>)).
- W8W-04 now has an exact fixture pointer, 11-table baseline, exact `rec-W8W-04-not-committed` audit row, debt=0, and exact final effect/receipt/inverse identities and counts ([plan:460–468](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L460-L468>)).
- W8W-09a/b each have an exact fixture pointer, 11-table baseline and identities, exactly one named `unknown_blocked` reconcile row and exactly one named unresolved debt row, zero authoritative delta, and exact final audit counts ([plan:511–519](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L511-L519>)).
- W8W-10-m1/m2/m3 each have an exact fixture pointer and identities, baseline-equal crash checkpoint, exactly one named not-committed reconcile row, debt=0, and exact post-retry final identities/counts ([plan:521–529](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L521-L529>)).
- W8W-11 has an exact fixture pointer, complete 11-table baseline, zero allowed audit delta, exact zero-drift final multiset, and process evidence. It remains supplementary, `p5_accounting=excluded`, and absent from the P5 coverage table ([plan:531–555](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L531-L555>)).

## Other required checks

| Area | Result | Evidence / disposition |
|---|---|---|
| Real backend target and W8-MISS-01 honesty | **PASS** | The kill target is a real scratch backend verified by PID, parentage, start time, command, `pg_stat_activity`, connection loss, and crash-recovery logs; recovery uses a fresh connection ([plan:343–355](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L343-L355>)). The plan expressly disclaims in-backend wasm execution and records W8-MISS-01 ([plan:90–95](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L90-L95>), [plan:599–604](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L599-L604>)). |
| PG-row-only recovery | **PASS** | Independent new-connection exports cover all 11 tables; negative inference requires complete retention/export proof, otherwise `unknown` ([plan:357–363](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L357-L363>)). W8W-03 and W8W-08 reconcile only from PG rows, not discarded responses ([plan:450–458](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L450-L458>), [plan:501–509](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L501-L509>)). |
| Incomplete evidence preservation | **PASS** | Run-scoped `O_EXCL` evidence, no overwrite/truncate/unlink/symlink following, immediate crash-pod writes, log-copy-before-cleanup, and INCOMPLETE on writer failure are required ([plan:383–388](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L383-L388>)). Prior evidence and run IDs are protected ([plan:25](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L25>)). |
| V26-INT-MISS-04 and other gaps | **PASS** | `V26-INT-MISS-04` remains `partially_advanced_not_closed`; transactional multi-file complete-summary and harness-crash completeness are expressly not implemented ([plan:595–597](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L595-L597>)). `V26-INT-MISS-01/02/03/05` and `W6-MISS-02..09` remain carried open with pass-by-citation forbidden ([plan:589–593](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L589-L593>)). W8-MISS-01..04 are explicit. |
| W2–W7 read-only and path exclusivity | **PASS** | W2–W7 source/history/evidence are read-only; new files are confined to `v26/w8/`; lane write sets are disjoint and integration is coordinator-only ([plan:16–25](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L16-L25>), [plan:105–142](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L105-L142>)). Protected-input before/after hashes are required ([plan:583–585](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L583-L585>)). |
| Gate/closeout/commit discipline | **PASS** | One authoritative command/token, red/no-token/no-handoff behavior, fixed family counts, explicit miss counting, green-only run-scoped handoff, independent review before closeout, per-path single commit, no amend/force push, and stop on red/crash are defined ([plan:559–585](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L559-L585>), [plan:608–618](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L608-L618>)). The master plan's stop/budget rules remain controlling. |
| No production/network/DuckDB/dependency install | **PASS** | Production/release/C1/C4/P0/P1/A11b, provider/network, DuckDB, dependency installation, and PG/wasmtime upgrades are expressly unauthorized ([plan:16–25](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L16-L25>)). The authoritative command uses `uv run --frozen --no-sync` ([plan:561–569](<docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md#L561-L569>)). |

## Orchestrate conditions

Proceed automatically on frozen plan SHA-256 `ab5c39dd36f63d565eacd89efed2351aeb25be537645c59bfc440e27891e3246` only. Orchestrate must preserve the real-backend target checks, exact prefix partition, typed conflict branch, authority-first/post-lock-reread evidence, seven-part/no-placeholder evaluator, W8W-11 exclusion, incomplete-evidence preservation, carried-open gaps, and stop/closeout/commit rules literally. Any subsequent plan amendment requires a new exact-baseline review.

**Final verdict: PASS — automatic Orchestrate may proceed.**

Review file: [v26-w8-final-deep-plan-review-2026-12-08.md](<docs/reviews/v26-w8-final-deep-plan-review-2026-12-08.md>)
