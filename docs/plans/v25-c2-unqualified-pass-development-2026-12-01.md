# v25 C2 Unqualified PASS Development Plan

## Goal

Produce an executable, multi-session implementation plan for reaching **true unqualified v25 C2 PASS** against the unchanged frozen obligation inventory: no owner-ruling substitution, no relocation-as-closure, no scope exclusion, no signoff acceptance, no weakened predicates, and no lifecycle/PostgreSQL spend until the exact frozen candidate and residual lifecycle rows are ready.

## Background

### Frozen inventory and honest baseline

- Frozen ledger: `v25/tests/fixtures/c2_spine/obligation_ledger.json`, sha256 `f6e1ba6a644bc991bb5c6f6e0c3ae57b4eafb66589e0ea5cbd6fe9987e921483`.
- Inventory shape: 5,837 entries = 798 cases, 516 branches, 4,488 function refs, 23 families, 12 done_when rows.
- WI-B machine audit reproduced the existing rollup with zero mismatches and found 103 active non-ordinary leaf closures: 80 cases + 23 branches.
- Removing those non-ordinary closures gives a counterfactual floor of 109 open cases, 150 open branches, 567 open function refs, 12 open done_when, and 22 open families. This is a floor, not a complete measure of uncertified v1 evidence.
- The last v1 seed closure digest `50ae40aa7866237879ba234cb64a797de9670f62ab9c35e7352a7414ac67dc2a` is baseline history only; it is not PASS evidence for the changed candidate.

### Current harness state after WI-C algebra foundation

- Schema-v2 algebra exists in `v25/rust/crates/pump/tests/c2_spine/evidence.rs` and `v25/tests/test_c2_contract.py`; 53/53 golden vectors pass in Rust/Python parity offline.
- Current emitter treats owner/residual rulings as historical only; with no migrated schema-v2 runtime bindings it honestly emits 0 closed / 5,837 UNBOUND.
- The algebra is not yet wired into the authoritative C2 gate acceptance path. `generate_closure` still consumes legacy binding stores, `parse_args` has no algebra phase, and the emitted algebra result shape is not yet the gate closure-document shape.
- L2 still hardcodes `l3_handoffs_closed=False` and `acceptance=False`; owner-isolation/external-I/O proof states remain non-proven stubs.
- WI-C-06 legacy binding migration and WI-C-07 replacement-L3/L2 integration remain unimplemented.
- Extraction consumer seams exist in Rust/Python, but the extraction artifacts currently live under `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_contract_extraction/` and use a different envelope from the fixture consumers.

### Extraction artifacts now available

- `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_contract_extraction/branch_arm_obligations.json` sha256 `6bf589f54032ae187bb1661d206e14a3affb1cb2ec9a6b5aec9e6a52c089a970`
- `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_contract_extraction/function_ref_dependency_map.json` sha256 `70c5b5ef955fb4c2cfe346fd57b30ce447eb8175a91be483b4b8cbfe35081860`
- `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_contract_extraction/independent_predicate_inventory.json` sha256 `5188be0c4db8ee21f6ba31babaafd7e1924ddac1ef5af476e7b9e454bf76e4eb`
- Extraction validation passes, covering all 516 branch rows, all 127 currently open branch rows, all 4,488 function refs, and all 35 parent rows.
- Caveat: 269 Return/Raise/ExceptHandler rows have exact successor-predicate paths; 247 If rows have exact edge facts but unresolved original arm direction, so the conservative interim is `both_directions` unless contract extraction/Oracle resolves otherwise.

### Oracle adjudication rules now binding

- Observable equivalence means durable DB state/payload/reason bytes, journal records, caller-visible outcome/control flow, invocation/egress counts, and causal read/write order.
- Representation may differ only when those observables are preserved. Persisted or trust-boundary text must be byte-exact.
- Python degrade-to-continue behavior must be reproduced; a stricter Rust stop is divergence, not equivalence.
- Rust may be stricter only outside Python-defined domains, and such branches never count toward inventory rows.
- Row-ID mentions in ledgers/reports/comments are not evidence.
- Compile-fail/static/typestate evidence never closes a row standalone. Admitted typestate/successor evidence requires machine-extracted original-rule admission, runtime-boundary rejection when reachable, positive control, and mutation witness.
- Merged spine may share implementation sites, never row evidence.
- Owner rulings are immutable historical dispositions, never active closure.
- Direct SQL seeding is not constructibility evidence.
- Real fair rows require real fair scheduler behavior, not relabeled single-entry evidence.
- PASS-grade R5 topology requires a production host executable plus ordinary registry discovery, not only a compiled test child/in-memory registry.
- Lifecycle remains prohibited until the candidate is frozen, post-freeze offline rows are closed through the dual-seed aggregator, exact lifecycle-dependent residual requirements are machine-derived, and an exact detached permit exists.

### Production runtime seam facts

- `v25/rust/crates/pump/src/main.rs:1-4` is still a skeleton exiting `2`; no production host executable, round loop, or ordinary registry discovery exists.
- `OwnerCore` is owner-thread-bound (`dispatch/owner.rs:87-105`); DB access uses separate control/service sessions (`db.rs:820-880`).
- Journal and DB truth are reconciled through `worker::reconcile_original` and `owner::reconcile_journal_recovery`; no scan-first production orphan classifier exists.
- `HostRead::Effects/Runs/Scopes/Request` primitives exist in `db.rs`, but production owner code does not use them; terminal effects are invisible to `host_effects`.
- Journal supports `database_terminal_no_outcome` shape, but no production writer emits it.
- `prepared_without_dispatch` always derives from existing prepared records, so prepared-missing is unconstructible without new semantics/evidence.
- `RoundStats` has the exact 20-field shape and merge/progress logic in `types.rs`, but no round driver populates rounds/scope_visits/new_opportunities/orphan_blocked/manual_debt_ids/pending_work/stop_reason.
- No fair roster/cursor/ordering/attempted-set/resume-cursor machinery exists; `journal::Record` lacks the `seq()` accessor needed for fair prepared ordering.
- Strict NOIO currently conflates single/fair semantics; Python only appends the no-I/O finished record in fair mode, while Rust always writes it.
- Exact implementation seam catalog: S1 scan-first orphan classification, S2 terminal/corrupt claim conflict writer, S3 resume/prepared-missing, S4 owner round/stats, S5 fair entry, S6 strict NOIO phase gate, S7 conditional owner-scope guard, S8 production host/registry topology, S9 semantic parity adaptations.

### Constraints and evidence artifacts

- PostgreSQL, `V25_C2_L3_DRIVER`, lifecycle execution, commit, and push remain prohibited unless a future explicit authorization says otherwise.
- Cargo manifests/lockfiles, frozen Python reference files, old receipts, owner signoff, SQL files, `.oracle-inputs` transport copies, and unlisted files remain forbidden for implementation edits.
- Key evidence directory: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/`.
- Program plan: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_program_plan_20261130.md` sha256 `5c0064e0d3fdcc0b7cc15c1f378e225a39a591e1a15cd7f6fe9ff10c27cbf734`.
- WI-A matrix: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_wi_a_portmap/port_matrix.md` sha256 `a79432de3d9e940b5f411cfd3c5cbea20226ef70d1af2747a806329bf6af2bf0`.
- WI-B algebra spec: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_wi_b_algebra/wi_b_pass_algebra_spec.md` sha256 `7a68f5a36f46ffefe5c4f4147a5b97514c6239a99769d751c9b935c569307852`.
- Adjudication matrix: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_adjudication_reconciliation/binding_adjudication_matrix.md` sha256 `4b70bffba6621374147aa4eb731872be472be95132fdabc78735e36c666583cf`.
- Implementation sequence: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_adjudication_reconciliation/implementation_sequence.md` sha256 `90a2ed28cff608580b7aa977a3648922c344a8ec0d96309759db0126d112a5b2`.
- Algebra implementation report: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_impl_algebra/implementation_report.md` sha256 `9fa2df558e6abd2d6599f018ce3db1982a2ce977767cc47beede7340957aca7d`.
- Oracle adjudication export: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/oracle_c2_pass_adjudication_20261201.md` sha256 `b5318e381af711c1678ea74315b9c37bceeb33b25accdc8573bb3b165c96f450`.
- Historical L3 receipt is immutable sha256 `14641d3fcd01cf4110086cfda4b855584959e87a1a774bfbe4a55213072c5f07`; historical lifecycle digest `a7024a812ca9d01bfaebabeae108a185d479f1154222826cce555d7a7ae42d32`.

## Open Questions

- Which of the 247 If branch rows can have exact arm direction reduced from conservative `both_directions` through machine-extracted contract evidence?
- Are any typestate/merged-spine successor rows explicitly admitted by original contract text, row by row?
- Is dynamic lease timestamp input reachable at a production boundary, and exactly how must naive/non-datetime values behave?
- Can all required terminal/manual/fair/scheduler behavior be implemented without v24 SQL or durable-format changes? Current evidence says SQL edits are not automatically required, but exact contract extraction may escalate specific cases.
- Does any contract row actually require a distinct typed outcome for journal-prepared/DB-missing state? Current evidence supports skip/no-write/no-progress parity; otherwise the row is residual pending adjudication.
- What exact startup-document and post-freeze evidence paths will the owner authorize? The design uses one approved registry snapshot, but exact paths cannot be invented by implementation.
- Which typed ledger/proof/handoff requirements remain lifecycle-dependent after post-freeze aggregation, and which subset of the pre-approved potential-recipe catalog will the detached permit select?
- Will the owner authorize future PG rehearsals or only the single final lifecycle? Default remains no PostgreSQL and no lifecycle now.

## References

- Prior plan: `docs/plans/v25-m1-c2-shared-worker-spine-plan-2026-11-29.md`
- Prior investigations: `docs/investigations/v25-c2-completion-path-2026-11-30.md`, `docs/investigations/v25-c2-owner-adjudication-pass-blocker-2026-11-30.md`
- PASS evidence root: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/`
- Bounded plan critique: `docs/reviews/v25-c2-unqualified-pass-plan-critique-2026-12-01.md`

---

# Implementation Specification

This document is the implementation specification to append to `docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md`. The original **Goal**, **Background**, **Open Questions**, and evidence references remain the baseline; bounded critique corrections are incorporated where exact code evidence showed the first draft was unschedulable or underspecified. This session performs no implementation, PostgreSQL startup, lifecycle execution, `V25_C2_L3_DRIVER` use, commit, or push.

### Critique corrections incorporated

`docs/reviews/v25-c2-unqualified-pass-plan-critique-2026-12-01.md` verified that the initial plan preserved the generated Oracle draft, then identified eight correctness gaps. This plan applies those corrections rather than dropping the affected details:

1. candidate-relative declarations are separated from post-freeze runtime binding evidence to break the candidate-hash fixed-point cycle;
2. `src/dispatch.rs` and `tests/c2_spine.rs` are explicit authorization/module-mount prerequisites;
3. post-freeze closure uses one deterministic dual-seed aggregator instead of impossible per-seed cross-validation;
4. lifecycle residuals use typed ledger/proof/handoff requirement IDs, including unproven proof cells;
5. prepared-missing behavior is split into skip/no-write parity, no-op outside the prepared set, or an exact residual;
6. production round/NOIO composition requires a feature-independent owner stepping seam plus explicit parked stop/release/resume transitions;
7. the recipe map is a pre-freeze conservative potential catalog, with residual-only selection deferred to the detached permit;
8. S8 reuses the existing approved-snapshot registry authority instead of inventing a second registry-directory protocol.

## 1. Summary

The route to true unqualified v25 C2 PASS is a fail-closed migration from the current schema-v2 algebra foundation and legacy runtime binding stores to candidate-bound behavioral evidence. First integrate the completed extraction artifacts into both existing consumers, migrate in-tree binding declarations, and build the receipt/L2 validators. Then implement the serial production seams and topology, replace proof stubs with generated inventories, and freeze the exact candidate. Candidate-bound runtime evidence is necessarily post-freeze output: run both offline seeds, aggregate their raw outcome archives in one deterministic post-dual-run step, hydrate declarations with the real manifest hash and run IDs, derive residual lifecycle requirements, and only then request one separately authorized lifecycle. The design reuses the existing `OwnerCore`, `HostRead`, `HostJournal`, typestate transitions, fake PostgreSQL peer, Rust/Python parity algebra, and Python v24 behavior as the reference; it does not create a parallel worker or alter the frozen ledger, v24 reference, SQL, Cargo manifests, or historical artifacts.

The decisive artifact boundary is fixed-point-free: source-tree artifacts may contain candidate-relative declarations, proof inventories, test/mutation requirements, and a conservative lifecycle-recipe catalog, but must not contain the final candidate hash, final seed run IDs, postrun bindings, or final residual closure. Those values exist only in explicitly authorized post-manifest evidence outputs. This ordering avoids the impossible cycle in which writing a final candidate-bound binding into the candidate tree changes the candidate hash that the binding asserts.

---

## 2. Current-state analysis

### 2.1 Harness and acceptance flow

**Direct observation:** The authoritative Python gate currently supports only `prepare`, `replay`, `controls`, and `l2`; it has no algebra phase. L2 runs profile/identity validation, regression commands, seed 0 and seed 25, identity snapshots, normalized-digest comparison, and coverage checks. It then sets `l3_handoffs_closed=False` and computes acceptance from that hardcoded value. [`v25/tests/test_c2_contract.py:2215-2307`, `v25/tests/test_c2_contract.py:3568-3640`]

**Direct observation:** Rust `c2_authoritative_aggregation_driver` runs all case modules, reverses ordering for seed 25, and calls `evidence::generate_closure` when `PG_AGENT_C2_SEED_DIR` is set. [`v25/rust/crates/pump/tests/c2_spine.rs:50-153`]

**Direct observation:** `generate_closure` verifies the frozen ledger hash and consumes `bindings::case_bindings()` plus legacy branch bindings. It rejects some legacy bases but still treats the legacy stores as the active binding source. [`v25/rust/crates/pump/tests/c2_spine/evidence.rs:411-480`, `v25/rust/crates/pump/tests/c2_spine/bindings.rs:1-218`]

**Direct observation:** The WI-C-01..05 foundation already provides schema-v2 validation, candidate identity validation, historical-disposition separation, 53 Rust/Python vectors, and an honest 5,837-row open result. It explicitly leaves WI-C-06, WI-C-07, proof inventories, production seams, and runtime evidence incomplete. [`prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_impl_algebra/implementation_report.md`, `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_impl_algebra/algebra_remaining_checklist.json`]

**Inference:** The active acceptance path must be migrated atomically in Rust and Python. Retaining a legacy fallback would create two closure semantics and could allow a v1-shaped binding to bypass schema-v2 candidate/run/mutation validation.

### 2.2 Production owner and data flow

**Direct observation:** `OwnerCore` is owner-thread-bound and owns `HostDb`, `HostJournal`, stats, stop state, model capability, registry, and recovery state. `Pump` owns the typestate transitions from idle through captured execution and finish. [`v25/rust/crates/pump/src/dispatch/owner.rs:87-105`, `v25/rust/crates/pump/src/dispatch/owner.rs:1978-2065`]

**Direct observation:** `db.rs` exposes nine explicit `HostRead` variants, including scopes, runs, effects, effect, run pins, and request. These readers map to the existing `v24.host_*` SQL functions and are the intended read boundary. [`v25/rust/crates/pump/src/db.rs:140-270`]

**Direct observation:** `HostJournal::Record` exposes raw bytes, parsed value, event type, effect ID, and run ID, but no sequence accessor. [`v25/rust/crates/pump/src/journal.rs:36-119`]

**Direct observation:** Rust already contains original-token/replacement-token types, no-I/O plans, prepared execution, lease observations, and reconciliation helpers. `reconcile_original` distinguishes same-token settle, changed-token conflict, and terminal database state. [`v25/rust/crates/pump/src/dispatch/pending.rs`, `v25/rust/crates/pump/src/worker/reconcile.rs:1-63`]

**Direct observation:** `RoundStats` already has the exact 20 fields, narrow merge, and progress formula. It is not yet populated by a single-round or fair-round driver. [`v25/rust/crates/pump/src/types.rs:160-344`, `v24/host/worker.py:46-81`]

**Direct observation:** The production executable remains a four-line skeleton that exits 2. [`v25/rust/crates/pump/src/main.rs:1-4`]

**Inference:** Add owner-local orchestration modules around the existing typestate spine. Keep DB reads, journal writes, token ownership, and settlement on the owner thread. Do not duplicate `HostDb`, `HostJournal`, claim, prepare, execution, or finish logic.

### 2.3 Python parity boundary

The frozen Python implementation is the behavioral oracle, not an editable implementation target. Important parity rules include:

- fair roster normalization, cursor advancement, host/business fairness, prepared ordering, and state pruning; [`v24/host/worker.py:210-262`, `v24/host/worker.py:294-321`, `v24/host/worker.py:419-466`, `v24/host/worker.py:561-601`]
- scan-before-recovery and terminal conflict ordering; [`v24/host/worker.py:378-417`, `v24/host/worker.py:645-708`]
- mode-specific pin validation and reread-error behavior; [`v24/host/worker.py:1046-1070`, `v24/host/worker.py:1372-1413`]
- exact no-I/O and crash windows; [`prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_contract_extraction/production_seam_prerequisites.json`]
- exact executor-error and inspect-failure payloads; [`prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_contract_extraction/production_seam_prerequisites.json`]

The plan therefore treats any stricter Rust stop within a Python-defined domain as a parity failure unless an Oracle adjudication changes the contract.

---

## 3. Governing constraints and status model

### 3.1 Statuses

| Status | Meaning |
|---|---|
| **offline-implementable-now** | Code, fixtures, fake-boundary tests, static inventory generation, and offline parity can be implemented now. |
| **future-authorized-PG-rehearsal** | Implementation can proceed offline, but the stated production behavior cannot be validated authoritatively without a separately authorized PostgreSQL rehearsal or lifecycle. |
| **single-lifecycle-only** | Evidence must come from the one future freeze-bound, detached-permit lifecycle. No rehearsal or synthetic projection can discharge it. |

These statuses follow `implementation_sequence.md` and `implementation_sequence.json`, which explicitly prohibit PostgreSQL and lifecycle work in the next offline phase. [`prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_adjudication_reconciliation/implementation_sequence.md`, `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_adjudication_reconciliation/implementation_sequence.json`]

### 3.2 Protected and forbidden paths

The frozen obligation ledger remains immutable:

- `v25/tests/fixtures/c2_spine/obligation_ledger.json`
- SHA-256 `f6e1ba6a644bc991bb5c6f6e0c3ae57b4eafb66589e0ea5cbd6fe9987e921483`

Do not edit:

- v24 Python reference files;
- v24 SQL files;
- Cargo manifests or lockfiles;
- historical receipts;
- owner signoff files;
- network sandbox policy;
- `.oracle-inputs` transport copies;
- unlisted paths.

The draft authorization explicitly marks `owner.rs`, `journal.rs`, `db.rs`, `types.rs`, `registry.rs`, and `main.rs` as simultaneously requested and identity-protected. Therefore:

- S1–S4 and S6–S7 must use existing interfaces where possible.
- S5 must not add `Record::seq()` unless a signed protection revision is granted; the primary design extracts and validates `seq` from the parsed record value.
- S8 requires an OG8-style protection revision covering exact base hash, permitted change, post-change hash, and owner authorization for `main.rs` and `registry.rs`.
- Any need for SQL, Cargo, or v24 edits is an immediate stop and escalation.

The exact scope and stop conditions are defined by `scoped_edit_authorization_request.json`.

### 3.3 Artifact identity and authorization boundary

Use three distinct authorization/evidence stages; do not collapse them:

1. **Pre-freeze implementation authorization.** Covers source files, module roots, test harness files, static fixtures, generated proof inventories, candidate-relative binding declarations, synthetic validator fixtures, and the potential lifecycle-recipe catalog. These artifacts become candidate inputs and therefore must never contain the final candidate hash, final seed run IDs, final residual status, postrun bindings, or replacement receipt bytes.
2. **Post-freeze offline-evidence authorization.** After the manifest hash exists but before any lifecycle request, a separate exact authorization must name the evidence output paths for the two raw seed outcome archives, hydrated runtime binding records, post-dual-run aggregate closure, residual lifecycle requirement map, and validation reports. The current scoped authorization deliberately omits candidate-specific future runtime paths; obtaining this offline-evidence authorization is a scheduling prerequisite, not an implementation detail. These outputs are evidence only and must not become compile-time candidate inputs.
3. **Detached lifecycle permit.** Issued only after post-freeze offline closure is complete. It selects the exact residual recipes from the already frozen catalog and authorizes exactly one PG18 lifecycle plus its observation/archive/receipt paths.

In-tree binding declarations are schedulable requirements. Runtime binding records are hydrated post-freeze evidence. A declaration may name obligation/test/public-entry/mutation requirements, but remains pending until the deterministic aggregator attaches a real candidate hash and both seed run IDs. No implementation may write final runtime evidence back into the frozen candidate tree.

---

## 4. Execution index

| ID | Goal | Done when | Key files | Dependencies | Size | Status |
|---|---|---|---|---|---:|---|
| WI-C-04-consumers | Integrate extraction artifacts | Hashes, counts, IDs, and Rust/Python normalized output agree | Three `c2_contract` fixtures; `evidence.rs`; `test_c2_contract.py` | WI-C-01..05 | 2–4 d | offline-implementable-now |
| WI-C-06 | Migrate W1–W13/R2/token stores | Every legacy row becomes a candidate-relative declaration, pending requirement, or historical-only disposition; no v1 active closure | `bindings.rs`; all binding packet files; `evidence.rs` | C-03/C-04 | 5–10 d | offline-implementable-now |
| WI-C-07 | Receipt validator, L2 graph, recipe catalog schema | Synthetic receipt validation and L2 recomputation agree; hardcode removed; potential-recipe catalog is frozen before candidate freeze | `replacement_l3_receipt.rs`; `c2_spine.rs`; `test_c2_contract.py`; recipe map | C-02/C-05/C-06 | 5–9 d | validator offline; authoritative result single-lifecycle-only |
| WI-C-08 | Post-freeze dual-seed aggregation | Raw seed archives are aggregated once; runtime bindings hydrate real candidate/run identity; seed projections compare byte-equal | existing harness/CLI closure consumers; authorized evidence outputs | Freeze plus both offline seed runs | 3–5 d | post-freeze offline evidence only |
| WI-D-S1 | Scan-first orphan classification | Read-only classification precedes every recovery/write | `dispatch/orphan.rs`; `owner.rs` | C schema; Q11/Q12 | 3–5 d | implementation offline; validation future-authorized-PG-rehearsal |
| WI-D-S2 | Terminal/corrupt writer | Exact one-record writer; corrupt identity does not mutate | `orphan.rs`; `owner.rs` | S1; Q12 | 2–4 d | implementation offline; authoritative evidence single-lifecycle-only |
| WI-D-S3 | Resume/prepared-missing | No repeat execution; exact terminal, ready, claimed, missing behavior | `resume.rs`; `owner.rs` | S1/S2 | 3–5 d | implementation offline; authoritative evidence single-lifecycle-only |
| WI-D-S4 | Single owner round/stats | Existing spine produces exact `RoundStats` and stop semantics | `round.rs`; `owner.rs` | S1–S3 | 4–7 d | implementation offline; production validation future-authorized-PG-rehearsal |
| WI-D-S5 | Fair entry | Real multi-scope roster, cursors, order, fairness, and aggregation | `fair.rs`; `round.rs`; `owner.rs` | S4 | 5–8 d | implementation offline; authoritative fair evidence single-lifecycle-only |
| WI-D-S6 | Strict NOIO gate | Inert default; durable prepared-to-pre-dispatch pause; no invocation | `noio_gate.rs`; `owner.rs` | S3–S5 | 3–5 d | implementation offline; proof single-lifecycle-only |
| WI-D-S7 | Owner scope guard | Six cross-scope cases either close behaviorally or remain exact residuals | `cases_owner_flow.rs`; conditional `owner.rs` | S4/S5 | 2–4 d | offline tests; SQL validation future-authorized-PG-rehearsal |
| WI-D-S8 | Production host/discovery | Binary starts real owner loop and ordinary registry discovery | `main.rs`; `registry.rs`; `lib.rs` | S4/S5; protection revision | 4–7 d | implementation offline; production validation single-lifecycle-only |
| WI-D-S9 | Semantic parity | Each applicable Python/Rust divergence has exact parity test and mutation witness | `owner.rs`; `pending.rs`; plugin files | S5; seam extraction | 5–9 d | offline except reachable DB semantics |
| WI-E-01 | Owner-isolation inventory | Generated inventory reconciles with source/API/grants and all cells are witnessed | New Python generator/fixture; `evidence.rs`; gate | Stable S4/S5/S8 | 5–9 d | implementation offline; runtime proof future-authorized-PG-rehearsal |
| WI-E-02 | External-I/O inventory | Source/dependency scan exactly matches inventory and witnesses | New Python generator/fixture; gate; `evidence.rs` | S6/S8/S9; Q13 | 5–9 d | implementation offline; some proof future-authorized-PG-rehearsal |
| WI-E-03 | Offline behavioral evidence | Every non-lifecycle row has valid exact binding or named residual | Existing case files; C-06 artifacts | C-06; applicable D seams | 10–25 d | offline-implementable-now |
| Offline closure | Close all non-lifecycle rows | `offline_closure_complete=true`; no uncertain non-lifecycle dependency; zero active non-ordinary closures | C-08 aggregator outputs; static lifecycle dependency catalog | C/D/E plus freeze | 3–6 d | post-freeze offline evidence |
| WI-F-01 | Freeze and one lifecycle | Candidate, offline evidence permit, lifecycle permit, receipt, handoffs, and final dual-seed closure all bind one identity | `repin.rs`; `c2_l3_driver.rs`; `test_sql_boundary.py`; L2 | All prior exits | 5–10 d prep | single-lifecycle-only |

---

## 5. Phase 1 — WI-C-04 extraction consumer integration

### Goal

Install the completed extraction artifacts in the exact fixture paths and make both existing consumers validate and consume them:

- `v25/tests/fixtures/c2_contract/branch_arm_obligations.json`
- `v25/tests/fixtures/c2_contract/function_ref_dependency_map.json`
- `v25/tests/fixtures/c2_contract/independent_predicate_inventory.json`

Pinned hashes:

- `branch_arm_obligations.json`: `6bf589f54032ae187bb1661d206e14a3affb1cb2ec9a6b5aec9e6a52c089a970`
- `function_ref_dependency_map.json`: `70c5b5ef955fb4c2cfe346fd57b30ce447eb8175a91be483b4b8cbfe35081860`
- `independent_predicate_inventory.json`: `5188be0c4db8ee21f6ba31babaafd7e1924ddac1ef5af476e7b9e454bf76e4eb`

### Design and data flow

1. Read bytes from the fixture path.
2. Verify the exact artifact hash.
3. Parse the extraction envelope.
4. Validate envelope version, source references, source hashes, and exact ledger IDs.
5. Normalize records by exact obligation ID.
6. Join branches, function references, parent predicates, frozen ledger entries, and candidate bindings.
7. Preserve unresolved states and reasons; never convert uncertainty into an empty mapping.

The branch consumer must retain `both_directions` for all 247 `If` rows until exact source evidence independently identifies the arm. The 269 Return/Raise/ExceptHandler rows may use extracted successor direction.

Function-reference handling must reject empty mappings and any-one-closed rollups unless the exact adjudicated occurrence rule explicitly permits them. Parent predicates must be treated as unresolved when extraction cannot prove that no additional predicate exists.

### Files

- Modify `v25/rust/crates/pump/tests/c2_spine/evidence.rs`.
- Modify `v25/tests/test_c2_contract.py`.
- Add the three exact fixture artifacts.

### Done when

- All 516 branch rows, 4,488 function refs, and 35 parent rows validate.
- Rust and Python produce byte-identical normalized extraction documents.
- Wrong hash, duplicate ID, unknown ID, missing source hash, empty function mapping, and one-direction unresolved-`If` fixtures fail closed.
- No closure count changes merely because extraction artifacts are present.

### Dependencies and size

Depends on the existing WI-C-01..05 schema and consumer integration points. Estimated 2–4 engineer-days.

### Verification

Add a focused Rust extraction-consumer test named `c2_schema_v2_extraction` and run it plus the existing golden-vector corpus:

```text
cargo +1.96.0 test --manifest-path v25/rust/Cargo.toml -p pg-agent-pump \
  --test c2_spine --no-default-features --features gate-fake --locked --offline \
  c2_schema_v2_extraction

cargo +1.96.0 test --manifest-path v25/rust/Cargo.toml -p pg-agent-pump \
  --test c2_spine --no-default-features --features gate-fake --locked --offline \
  c2_algebra_golden_vector_corpus
```

Before WI-C-07 adds the public `--phase algebra` CLI, run the existing stdlib Python parity function directly by file import:

```text
python3 - <<'PY'
import importlib.util, json
spec = importlib.util.spec_from_file_location("test_c2_contract", "v25/tests/test_c2_contract.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
report = module.run_c2_algebra_vector_parity()
assert report["result"] == "pass", report["failures"]
print(json.dumps({"result": report["result"], "vector_count": report["vector_count"]}, sort_keys=True))
PY
```

After WI-C-07, the same parity must also be reachable through `python3 v25/tests/test_c2_contract.py --phase algebra --evidence-dir "$E"` under the guard/profile coupling.

### Stop conditions

Stop if:

- any artifact hash differs;
- the original extraction envelope cannot be mapped without guessing;
- branch direction would be inferred solely from `branch_type`;
- function-reference occurrence semantics remain unadjudicated but implementation would need to choose one;
- a new fixture path is required outside the scoped list.

No PostgreSQL or lifecycle authorization is relevant to this phase.

---

## 6. Phase 2 — WI-C-06 binding migration and WI-C-07 acceptance graph

### WI-C-06: binding migration

#### Goal

Convert W1–W13, R2, and token-repair stores from active legacy bindings into schema-v2 declarations and runtime-bound evidence requirements.

#### Required declaration and runtime schema shapes

Because the final candidate hash does not exist before freeze, split the schema-v2 fields into two artifacts:

**In-tree candidate-relative declaration** (compile-time/candidate input):

```text
binding_id
obligation_id
kind = "case"
closure_kind
test_id
required_test_ids
public_entry
trigger
observable
artifact_requirement_refs
provenance
original_contract_ref
```

Each branch declaration additionally carries:

```text
rust_site
original_arm
mutation_requirement
```

A function-reference mapping must carry exact source identity, mapping status, mapped obligation IDs, and validator identity. These requirements come from `acceptance_algebra_spec.json`.

**Post-freeze runtime binding record** (evidence output only, never a compile input) is the deterministic hydration of exactly one declaration with:

```text
candidate_hash
run_ids.seed0
run_ids.seed25
artifact_refs
mutation_witness
```

The runtime record is invalid if its declaration hash/ID is absent from the frozen candidate, if either seed outcome is missing, or if the mutation witness was produced against the candidate rather than a scratch copy. Declarations stay pending until this hydration validates.

#### Migration rules

- Preserve owner-ruling and residual files byte-for-byte as historical context.
- Do not translate `owner_judgment`, `compile_only`, `type_enforced`, `relocated`, or `derived_equivalence` into active closure.
- A legacy declaration without runtime evidence becomes `pending`, not closed.
- A stale candidate, wrong entry, missing seed result, missing mutation witness, invalid source site, or duplicate active binding is invalid evidence.
- A mutation must run against a scratch copy and fail the same discriminating assertion when the relevant condition/invariant is inverted.
- A passing test that does not distinguish sibling outcomes is not evidence.

#### Files

Modify:

- `v25/rust/crates/pump/tests/c2_spine/bindings.rs`
- `bindings_w1.rs` through `bindings_w13.rs`
- `bindings_r2_repairs.rs`
- `bindings_token_repair.rs`
- `v25/rust/crates/pump/tests/c2_spine/evidence.rs`

Do not modify the frozen ledger.

#### Done when

Every legacy packet row has exactly one declaration-stage disposition:

- candidate-relative schema-v2 declaration with complete provenance and explicit runtime evidence requirements;
- pending with machine-readable missing evidence;
- historical-only disposition.

The Rust closure emitter no longer treats the legacy packet as active closure evidence, and no in-tree packet claims final candidate-bound closure.

#### Verification

Run all 53 vectors and targeted negatives:

- legacy-only input;
- owner-ruling-only input;
- missing seed-25 result;
- wrong candidate;
- wrong public entry;
- duplicate binding;
- empty required test list;
- vacuous mutation;
- mutation that passes after inversion.

### WI-C-07: replacement receipt v2 and L2 integration

#### Goal

Split this work into **C-07a** and **C-07b**:

- **C-07a — offline validator and graph machinery.** Add replacement-receipt validation using synthetic miniature fixtures and make L2 recompute acceptance from closure, proofs, identity, and validated handoffs rather than hardcoded values.
- **C-07b — pre-freeze potential-recipe catalog.** Generate the exact frozen catalog of lifecycle-capable row/proof/handoff recipes after proof inventories exist but before candidate freeze. This catalog is a conservative superset, not the final residual selection. The later detached permit selects only machine-derived residual requirement IDs; extra unselected catalog entries are not lifecycle obligations.

#### Files

Add:

- `v25/rust/crates/pump/tests/c2_spine/replacement_l3_receipt.rs`
- `v25/tests/fixtures/c2_contract/recipe_row_handoff_map.json`

Modify:

- `v25/rust/crates/pump/tests/c2_spine.rs` to mount `replacement_l3_receipt`
- `v25/tests/test_c2_contract.py`
- `v25/rust/crates/pump/tests/c2_spine/evidence.rs`

`v25/rust/crates/pump/tests/c2_spine.rs` is currently outside the scoped authorization and declares each harness module explicitly. The first authorization amendment must add it before implementation; without that amendment this work stops rather than using an unlisted mount or `include!` workaround.

Use `owner_residual_r5.rs` only for reusable digest/archive mechanics. Do not reuse its fixed row allowlist, compiled test-child topology, or hardcoded zero-row result.

#### Receipt validation

Require:

- `format = "v25-c2-replacement-l3-receipt"`
- `v = 2`
- `synthetic = false`
- `lifecycle_count = 1`
- candidate manifest identity matching the L2 candidate;
- detached permit created after the manifest;
- ordered `replaces` chain beginning with the historical receipt and lifecycle digests;
- production host executable;
- ordinary registry discovery;
- exact recipe-row selection, where every selected recipe exists in the frozen potential-recipe catalog and every selected requirement ID is a machine-derived residual;
- one PG18 lifecycle identity;
- content-addressed observations;
- exactly the two handoffs:
  - `PGNUM/i_live_reader_readback`
  - `LANG-LIFECYCLE/rust_pg`.

Validate the acyclic graph:

```text
manifest
  → raw seed-0/seed-25 archives
  → post-dual-run offline aggregate closure and residual map
  → detached permit
  → lifecycle/archive
  → replacement receipt and postrun lifecycle bindings
  → final canonical closure
```

Reject cycles, unknown hashes, compile-time postrun inputs, wrong candidate identity, synthetic authoritative receipts, and mismatched recipe rows.

#### L2 behavior

Replace the hardcoded:

```text
l3_handoffs_closed = False
acceptance = final_l2_criteria_pass and l3_handoffs_closed
```

with:

1. Load no receipt in ordinary offline mode.
2. Load and validate a replacement receipt only when explicitly supplied.
3. Derive handoff state from the validator.
4. Derive final acceptance from the complete conjunction:
   - exact denominator;
   - all active leaves closed;
   - all rollups and independent predicates proven;
   - owner isolation proven;
   - external I/O proven;
   - same candidate across all evidence;
   - seed 0 and seed 25 canonical closures byte-equal;
   - both handoffs discharged;
   - no signoff or prose input.

Add:

```text
--phase algebra
--replacement-l3-receipt <path>
--assume-l3-receipt <path>
```

`--assume-l3-receipt` is projection-only. It may produce `projection_pass`, never authoritative acceptance.

#### Done when

- Rust and Python accept/reject every receipt vector identically.
- L2 without a receipt remains incomplete but computes all offline results honestly.
- A valid fixture receipt cannot compensate for an open row or unproven proof.
- A synthetic receipt is rejected in authoritative mode.
- The potential-recipe catalog is deterministic, covers every lifecycle-capable ledger/proof/handoff requirement known before freeze, and defines the exact residual-selection rule used by the later permit.
- The existing historical receipt remains immutable and is not used as a candidate replacement.

#### Verification

Required negative vectors include:

- candidate mismatch;
- wrong replacement chain;
- missing handoff;
- extra handoff;
- stale permit;
- synthetic authoritative receipt;
- postrun binding embedded at compile time;
- cycle;
- changed archive digest;
- recipe-row mismatch;
- valid receipt with open offline rows.

No real receipt is produced in this phase. Authoritative receipt validation is single-lifecycle-only.

### WI-C-08: post-freeze dual-seed aggregation

Per-seed processes cannot authoritatively validate the other seed. Use three distinct stages:

1. **Raw seed archives.** After candidate freeze, run seed 0 and seed 25 independently. Each process writes a raw, candidate-bound outcome archive to the exact post-freeze offline-evidence path. A missing or corrupt archive is `incomplete_open`; neither seed may project the other.
2. **Single deterministic aggregation.** After both raw archives exist, run one aggregator in the existing harness/CLI. It loads both archives, validates declaration identity, hydrates runtime binding records with the frozen candidate hash and both run IDs, validates mutation/artifact references, and derives the two normalized seed closure projections.
3. **Canonical closure.** Compare the two projections byte-for-byte and emit final canonical closure only when they are identical. Missing, corrupt, mismatched, or one-sided evidence is `invalid_evidence` or `incomplete_open`, never one-seed PASS.

The aggregator must not be a new Cargo target. It may be a mode of the existing C2 harness/CLI, but its input/output paths require the post-freeze offline-evidence authorization described in section 3.3.

---

## 7. Phase 3 — WI-D production seams

All production seam work must preserve the owner-thread boundary and use existing DB/journal primitives. Shared `owner.rs` edits are serialized.

`src/dispatch.rs` currently declares only `owner` and `pending`. Because Rust does not auto-discover sibling modules, the first authorization amendment must add `v25/rust/crates/pump/src/dispatch.rs` and mount `orphan`, `resume`, `round`, `fair`, and `noio_gate` there. No Cargo manifest change is required.

### WI-D-S1 — scan-first orphan classification

#### Goal

Implement `dispatch/orphan.rs` to classify journal/DB state before any recovery or settlement write.

#### State machine

```text
journal unfinished IDs
  → HostRead::Effect / scoped HostRead::Effects
  → identity and scope validation
  → status/lease/replay classification
  → live | expired-recoverable | expired-manual | terminal | corrupt
  → typed action plan
```

Classification is read-only. A live or manual orphan blocks or records debt and causes no recovery write. Expiry must use validated server time/lease observations; uncertain timestamp input is not definitely expired.

#### Files

- Add `v25/rust/crates/pump/src/dispatch/orphan.rs`.
- Modify `owner.rs` only for owner-local invocation and journal mutation.
- Reuse `db.rs`, `journal.rs`, `worker/recovery.rs`.

#### Done when

Fake-reader traces prove no recovery/write occurs before complete classification. Tests cover empty scans, mixed classes, malformed identity, read failure, lease boundary, and scope mismatch.

#### Status

Implementation offline-implementable-now. Real PG clock consistency and SQL revalidation require future-authorized-PG-rehearsal or the final lifecycle.

---

### WI-D-S2 — terminal/corrupt claim-conflict writer

#### Goal

Write exactly one `settlement_committed` journal record for a database-terminal effect whose dispatch started but did not finish or settle.

#### Admission

Require:

```text
database status ∈ {succeeded, failed, unknown, cancelled}
dispatch_started exists
dispatch_finished absent
settlement_committed absent
```

Reuse the original started claim exactly. Missing claim means empty token only where the reference admits it. Non-dict or malformed claim fails before mutation.

Payload:

```text
{
  "conflict": true,
  "reason": "database_terminal_no_outcome",
  "database_status": <status>
}
```

Do not call DB settlement or mint a replacement token.

#### Files

- `dispatch/orphan.rs`
- `dispatch/owner.rs`

`journal.rs` and `db.rs` remain unchanged unless a separately authorized interface need is demonstrated.

#### Done when

Tests prove exact bytes, idempotent repeat scan, all terminal statuses, malformed claim no-mutation, missing started record fail-closed, and append failure preserves uncertainty.

Authoritative fresh-owner evidence is single-lifecycle-only.

---

### WI-D-S3 — resume and prepared-missing

#### Goal

Implement `dispatch/resume.rs` for prepared-without-dispatch recovery without repeat execution.

#### Behavior and missing-state adjudication

Distinguish the three meanings of “missing”; do not invent one typed `prepared_missing` outcome:

1. **Journal prepared, DB point read returns error or no usable effect row.** Match the Python reference: skip that prepared ID, write nothing, make no progress, and continue scanning. This path has no durable mutation and therefore no new terminal journal bytes.
2. **No journal `effect_prepared` record.** The effect is outside `prepared_without_dispatch`; this planner performs no action. Any recovery obligation belongs to scan-first orphan classification or expiry recovery, not to prepared resume.
3. **Journal prepared but DB row is absent while contract evidence requires a distinct caller-visible typed outcome.** No such constructor is established by current evidence. Keep the affected rows explicitly open/residual and escalate for adjudication rather than manufacturing a production row or using direct SQL seeding.

Required ordinary behavior remains:

- Enumerate existing prepared records.
- Exclude finished and started records according to mode.
- Validate digest against the request.
- For terminal prepared-only rows, write `database_terminal_no_dispatch`.
- For ready rows, claim at most once using the shared attempted set.
- For claimed rows, require original token and lease sufficiency.
- Treat malformed evidence as fail-closed or skip exactly as the Python contract requires.
- Do not manufacture a prepared-missing production row. A helper test is not constructibility evidence.

The contract-permitted constructor for the skip/no-write case is ordinary production preparation followed by a stop before dispatch plus removal/unavailability of the DB effect only if an existing production fault-injection or contract-admitted boundary can produce that state. If no such boundary exists, the corresponding evidence is residual; test-only database editing is not evidence.

#### Files

- Add `dispatch/resume.rs`.
- Modify `owner.rs`.
- Reuse `journal.rs`, `db.rs`, `types.rs`.

#### Done when

Tests cover ready resume, claimed resume, stale token, digest mismatch, terminal prepared-only, host-only filtering, attempted deduplication, no repeat invocation, journal-prepared/DB-error skip with zero writes and zero progress, and absent-prepared-record no-op. Any row requiring a distinct typed missing outcome remains an exact residual pending adjudication.

Fresh-owner crash/resume evidence is single-lifecycle-only.

---

### WI-D-S4 — single-owner round and stats

#### Goal

Add `dispatch/round.rs` as the single-owner composition layer.

#### Flow

```text
idle owner
  → reconcile pending settlement
  → resume prepared
  → orphan scan/classification
  → recovery
  → discovery
  → claim
  → prepare
  → optional captured execution
  → finish/settle
  → idle owner + RoundStats
```

Use the existing `Pump<Idle>`, `InFlight`, and `Stopped` transitions. Do not add a parallel state machine. The current `Begun` type is private and `begin_prepared`/`Stepped` are `gate-fake`-only, so production `round.rs` cannot compose them as written. Implement one deliberately scoped owner seam instead: move the internal step result to a feature-independent `pub(crate)` owner API used by `round.rs`, while keeping the existing fake-only public test API as a thin compatibility wrapper if still needed. The production `live-http` compile check must prove this topology; do not expose plugin constructors, execution input, or original tokens outside the owner module boundary.

`RoundStats::merge` and `progress()` remain unchanged. Populate fields at their exact event boundaries. Preserve partial statistics when stopping.

#### Files

- Add `dispatch/round.rs`.
- Modify `owner.rs`.
- Reuse `types.rs`, `worker/reconcile.rs`, `worker/recovery.rs`.

#### Done when

Fake owner tests cover idle, stop-before-start, recovery, no dispatch, claim conflict, in-flight finish, budget exhaustion, and partial stop. Serialized stats contain exactly the existing 20 fields.

---

### WI-D-S5 — fair entry

#### Goal

Add `dispatch/fair.rs` as a real fair scheduler over the same owner spine.

#### Owned state

- normalized fixed roster;
- last visited scope;
- per-scope/class pick cursor;
- host streak capped at 3;
- per-scope prepared cursor;
- per-invocation attempted physical claim IDs;
- per-scope pending/debt/recovery state.

#### Algorithm

1. Normalize and UUID-sort explicit or discovered roster.
2. Validate complete startup journal ownership before writes.
3. Prune cursor/streak state outside the roster.
4. Visit scopes round-robin, wrapping by UUID.
5. For each scope:
   - reconcile;
   - orphan scan;
   - prepared resume;
   - orphan scan;
   - expiry/recovery;
   - orphan scan;
   - ready discovery;
   - class selection;
   - claim/execute/finish.
6. Choose business only when business exists and no host exists or host streak is exactly three; otherwise choose host.
7. Pick strictly after the per-class cursor, wrapping.
8. Order prepared records by validated `(seq, effect_id)` from parsed journal values.
9. Preserve fair counters, debt union, recovery `has_more`, visit count, and stop reasons exactly.

#### Files

- Add `dispatch/fair.rs`.
- Modify `dispatch/round.rs` and `owner.rs`.
- Do not modify `v24/host/worker.py`.

#### Journal sequence decision

Primary implementation: parse and validate the existing `seq` field from `Record::value()`. Do not add a `seq()` accessor to protected `journal.rs` unless an exact protection revision is granted.

#### Done when

Tests distinguish two or more scopes and prove roster normalization, cursor rotation, three-host fairness, prepared rotation, stale pruning, invalid page/cursor failure, empty roster, blocked-no-progress, and budget exhaustion.

Authoritative production fair behavior is single-lifecycle-only.

---

### WI-D-S6 — strict NOIO gate

#### Goal

Add `dispatch/noio_gate.rs` with an inert-by-default owner-local pause mechanism.

#### Required boundary

The gate may pause only after durable `effect_prepared` and before:

- `dispatch_started`;
- captured callable creation;
- provider/tool/resource invocation;
- external egress.

It must not inject an outcome, mint a token, advance a phase, or convert a stop into success.

Single and fair mode must preserve their differing journal behavior. The Python reference writes the no-I/O finished record only in fair mode; Rust must not unconditionally write it for both modes.

Define and test this parked-state transition table:

| Parked transition | Required behavior |
|---|---|
| `parked → release` | Resume the original captured path exactly once; no duplicate prepare or invocation. |
| `parked → stop/cancel` | Stop without success, finish injection, external invocation, or settlement forgery; preserve partial stats/debt exactly. |
| `parked → drop/SIGKILL → fresh-owner resume` | S3 resume rules apply; prepared work may execute at most once and never repeats completed external I/O. |
| `release/stop race` | Exactly one terminal decision wins. Release-after-stop must not invoke; stop-after-release cannot erase an already durable outcome. |
| owner dropped without process death | Dropping the owner must not implicitly release parked work or write a finish record. |

The gate composition must use the same feature-independent owner stepping seam selected in S4; a `gate-fake`-only method is not a production seam.

#### Files

- Add `dispatch/noio_gate.rs`.
- Modify `owner.rs`.
- Modify plugin files only if the exact phase boundary cannot be reached at the owner layer.

#### Done when

Offline tests prove default inertness, exact park boundary, release behavior, no invocation before release, no result injection, every row of the parked transition table, and both single/fair journal distinctions. SIGKILL/fresh-owner zero-I/O evidence is single-lifecycle-only.

---

### WI-D-S7 — conditional owner-scope guard

#### Goal

Test six cross-scope operations before changing product behavior:

- single/fair `prepare`;
- single/fair `release`;
- single/fair `inspect`.

Only add a guard if ordinary tests demonstrate an actual gap. The guard must run before dispatch or scoped DB mutation and must not replace SQL grant proof.

#### Files

- `v25/rust/crates/pump/tests/c2_spine/cases_owner_flow.rs`
- Conditional `dispatch/owner.rs`
- `db.rs` only if an existing boundary cannot express the required check and a protection revision is granted.

#### Done when

Each applicable cell has a discriminating deny and same-scope positive control, or is explicitly residual with a machine reason.

---

### WI-D-S8 — production host executable and registry discovery

#### Goal

Replace the skeleton binary with the ordinary production host topology without adding a Cargo target or using the backend launcher.

#### Design

`main.rs` must:

1. parse a versioned startup document;
2. validate config and registry paths before DB opening;
3. construct one current-thread runtime;
4. open existing control/service DB sessions;
5. discover and validate the registry;
6. construct one owner;
7. run single or fair rounds;
8. emit sanitized typed status.

Use the existing approved-snapshot authority boundary rather than inventing a second registry-directory protocol. The versioned startup document names exactly one external registry snapshot path plus its expected digest and revision. The host validates path/permissions, reads the bytes, calls `ApprovedSource::capture` for raw-byte/digest/revision validation, and installs the result through `Registry::initial`. If contract evidence later requires multiple snapshots, stop and specify an exact deterministic selection rule; do not implement ambiguous root walking.

The startup document must also define:

- single versus fair mode and the exact roster source;
- round count, budget, no-progress, and shutdown termination conditions;
- sanitized status/exit codes;
- signal/stop handling and the path by which a fresh process resumes;
- DB connection identity and registry snapshot identity.

Config-only validation must not open DB connections. Any new startup-fixture path is outside the current scoped authorization until explicitly added.

#### Files

- `main.rs`
- `registry.rs`
- `lib.rs`

This requires an OG8-style protection revision before implementation.

#### Done when

Offline build and fixture discovery tests prove:

- duplicate/ambiguous entries reject;
- wrong artifact digest rejects;
- invalid path/permissions reject;
- config-only mode opens no DB;
- ordinary registry input is external to the binary;
- backend launcher is not used as the host;
- binary identity is archived for later receipt binding.

Production topology validation is single-lifecycle-only.

---

### WI-D-S9 — semantic parity adaptations

Implement each adaptation as a separate packet with a dedicated positive control and mutation witness:

1. **Model preflight:** adapter absence and preflight failure become no-I/O failure before history, pins, or build.
2. **Claim reread:** committed claim followed by reread error becomes skip/non-progress, not owner stop.
3. **`lease_ok`:** DB error, nonclaimed status, and token mismatch return false.
4. **Lease parsing:** preserve `fromisoformat`, invalid-string zero, non-datetime zero, naive-UTC behavior where reachable; do not broaden reachability.
5. **Fair pins:** strict malformed page/cursor failure in fair mode; degradation to `pins_unavailable` in nonfair mode.
6. **Executor errors:** fair re-raises; nonfair maps tool/resource failures to exact unknown payloads.
7. **Inspect:** all adapter/preflight/invocation failures use reason `inspect_failed`, not adapter messages.

Files:

- `dispatch/owner.rs`
- `dispatch/pending.rs`
- `plugins/tool.rs`
- `plugins/resource.rs`
- conditional `db.rs`/`clock.rs` only under exact protected-path authorization.

---

## 8. Phase 4 — proof inventories and offline behavioral evidence

### WI-E-01 — owner isolation inventory

#### Goal

Replace `owner_isolation_section()`'s hardcoded `not_proven` result with a generated inventory and runtime witness validator.

#### Files

- Add `v25/tests/c2_owner_isolation_inventory.py`.
- Add `v25/tests/fixtures/c2_proof/owner_isolation_inventory.json`.
- Modify `v25/rust/crates/pump/tests/c2_spine/evidence.rs`.
- Modify `v25/tests/test_c2_contract.py`.

#### Inventory

Enumerate actor × entry path × operation × object × scope relation. Actors include same-scope owner, other-scope owner, non-owner SQL role, unprivileged principal, stale token, and wrong process/backend.

Each applicable cell requires:

- expected allow/deny/redaction;
- exact test ID;
- positive and negative controls;
- invocation witness;
- durable-state witness;
- disclosure/redaction witness where relevant;
- process/backend identity where relevant.

The generator must fail if a public API, grant, or entry path is absent from the inventory or appears without classification.

#### Done when

The generated inventory is a candidate input and must not embed the final candidate hash. Post-freeze runtime proof witnesses bind the frozen candidate hash, inventory hash, run ID, and exact cell ID. `state=proven` only when all entries have validated same-run witnesses. `state=violated` overrides all absence claims. Otherwise `state=not_proven`.

Full SQL-grant and runtime ownership proof may require future-authorized-PG-rehearsal or the final lifecycle.

### WI-E-02 — external-I/O inventory

#### Goal

Replace `external_io_section()`'s hardcoded stub with a generated source/dependency inventory and runtime witness validator.

#### Files

- Add `v25/tests/c2_external_io_inventory.py`.
- Add `v25/tests/fixtures/c2_proof/external_io_inventory.json`.
- Modify `evidence.rs`.
- Modify `test_c2_contract.py`.

#### Inventory categories

- network egress;
- process spawn;
- filesystem write;
- sensitive filesystem read;
- environment/secret read;
- Unix socket;
- clock;
- randomness.

The generator scans source and dependency closure. Every scan hit must match an inventory entry; every inventory entry must correspond to a scan hit or a machine-extracted exclusion reason.

A clean sandbox exit, scrubbed environment, or Unix socket use alone is not proof. Each forbidden operation needs a negative probe; each allowed operation needs a positive control proving observability.

#### Done when

The state is exactly `proven`, `violated`, or `not_proven`; no boolean shortcut is accepted. The static inventory must not embed the final candidate hash. Post-freeze witness records must bind the closure candidate hash, inventory hash, run ID, and exact boundary/cell ID.

Some runtime witnesses may require future-authorized-PG-rehearsal.

### WI-E-03 — offline behavioral evidence

#### Goal

Bind ordinary behavioral evidence for all eligible non-lifecycle rows.

#### Files

Use existing row-owning files:

- `cases_owner_flow.rs`
- `cases_r2_rejection.rs`
- `cases_units.rs`
- `cases_red_falsifiers.rs`
- applicable W1–W13, token, fault, and toollease case files listed in the scoped authorization.

Do not create helper-only closure claims. Every declaration must name a public or contract-permitted entry, exact observable, required tests, and mutation requirement. Final runtime evidence must hydrate that declaration with the candidate hash, both seed run IDs, artifact references, and mutation witness after freeze.

#### Done when

Each non-lifecycle row is either:

- actively closed by a valid schema-v2 behavioral binding; or
- residual with exact missing witness and lifecycle classification.

A row cannot be made lifecycle-dependent merely because its current test is inconvenient.

---

## 9. Phase 5 — offline schema-v2 closure

### Goal

Close the complete frozen inventory offline wherever contract evidence permits and derive residual lifecycle rows mechanically.

### Algorithm

1. Load and hash the frozen 5,837-row ledger.
2. Validate exact denominator:
   - 12 done_when;
   - 23 families;
   - 798 cases;
   - 516 branches;
   - 4,488 function refs.
3. Validate all active bindings.
4. Close cases and branches only through `behavioral` or admitted `typestate_successor`.
5. Validate exact function-reference mapping and occurrence semantics.
6. Evaluate independent parent predicates.
7. Compute families and done_when rows from exact child IDs, never emitted counts.
8. Validate owner-isolation and external-I/O proof state.
9. Run the post-dual-run aggregator, compare seed 0 and seed 25 canonical closure projections byte-for-byte, and emit canonical closure only after both raw seed archives validate.
10. Derive residual lifecycle classification by walking open typed requirement dependencies.

### Required outputs

Add or populate:

- static in-tree `v25/tests/fixtures/c2_contract/lifecycle_row_classification.json` dependency/capability map;
- post-freeze residual lifecycle requirement output at an explicitly authorized evidence path;
- canonical closure documents from both consumers.

Use typed requirement IDs rather than assuming every dependency is a frozen ledger row:

```text
ledger:<obligation_id>
proof:owner_isolation:<cell_id>
proof:external_io:<boundary_id>
handoff:<handoff_id>
```

The final residual classification contains:

```text
requirement_id
kind
classification: not_required | required | uncertain
source_ref
dependency_refs
recipe_or_handoff_ref
reason
```

`uncertain` is a lifecycle-permit blocker. No hardcoded count or family-wide assignment is permitted. Every `not_proven` proof cell must either map to an approved lifecycle recipe/witness or keep `offline_closure_complete=false`; a `violated` proof cell is a pre-freeze implementation failure, not a lifecycle residual. Required falsifier: all ledger rows closed plus one unmapped `not_proven` proof cell must not report offline closure complete.

### Completion semantics

Use two separate fields:

- `offline_closure_complete`: all non-lifecycle requirements have valid evidence and all remaining requirements have exact approved lifecycle dependencies;
- `closure_complete`: every inventory row is closed.

Thus `offline_closure_complete=true` does not imply final PASS. If lifecycle rows remain open, `closure_complete=false`.

### Done when

- both Rust and Python produce identical canonical closure bytes;
- all non-lifecycle rows are closed;
- zero active non-ordinary closures exist;
- no uncertain lifecycle classification remains;
- all open rows are machine-derived;
- proof states are either `proven` or exact blockers;
- no synthetic receipt or signoff contributes to closure.

Required status report must include the exact residual rows, including the current counterfactual floor categories of 109 cases, 150 branches, 567 refs, 12 done_when, and 22 families where applicable. Those figures are a diagnostic baseline, not a target shortcut. [`prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_wi_b_algebra/wi_b_pass_algebra_spec.md`]

No PostgreSQL or lifecycle execution is permitted at this phase.

---

## 10. Phase 6 — WI-F-01 freeze and single lifecycle

### 10.1 Pre-freeze preparation

Compile-only and fixture-only lifecycle support may be prepared only if explicitly authorized. This includes:

- `v25/rust/crates/pump/tests/c2_l3_driver.rs`
- `v25/tests/test_sql_boundary.py`

Do not set `V25_C2_L3_DRIVER`, start PostgreSQL, or execute lifecycle code during offline implementation.

### 10.2 Freeze

Before freeze, complete all candidate inputs: source, harness, extraction fixtures, binding declarations, proof inventories, static lifecycle dependency/capability map, and the approved potential-recipe catalog. Approval of that catalog must be an explicit user/owner authorization event recorded outside the candidate tree and is distinct from the later detached lifecycle permit. This approval authorizes which recipes may be selected; it is not row-closure evidence, signoff evidence, or PASS input.

Use `candidate_manifest_schema.json` and `repin.rs` to create a canonical manifest containing:

- clean exported tree;
- no dirty overlay;
- exact file hashes;
- owner source hash;
- Cargo lock hash;
- binary hash;
- build profile;
- toolchain and target;
- feature set;
- schema and vector hashes;
- repin lineage.

Compute `manifest_hash` over the canonical manifest with `manifest_hash` removed. Any change after freeze invalidates all prior bindings, proofs, receipts, vectors, and graph nodes.

Immediately after freeze, obtain the separate post-freeze offline-evidence authorization for exact output paths, run seed 0 and seed 25 offline, execute the WI-C-08 aggregator, and derive final residual lifecycle requirements. Only if that offline closure reaches `offline_closure_complete=true` may the lifecycle permit be requested.

### 10.3 Detached permit

Request a detached permit only after offline closure is complete. It must specify:

- exact manifest hash;
- exact frozen potential-recipe catalog hash;
- exact selected residual requirement IDs and their catalog recipes;
- one PG18 lifecycle;
- postmaster identity;
- allowed paths and observations;
- kill point for NOIO/crash recipes;
- archive and cleanup requirements;
- retry policy.

No post-start retry, second postmaster, lifecycle reset, backdating, direct SQL seeding, or candidate repair is permitted.

### 10.4 Lifecycle execution

The future authorized session must:

1. verify manifest, permit, environment, binary, registry, and recipe hashes;
2. start exactly one approved PostgreSQL lifecycle;
3. use the production executable and ordinary registry discovery;
4. execute each exact recipe;
5. capture durable state, journal bytes, PIDs/backend IDs, invocation counts, egress witnesses, and typed results;
6. archive observations before teardown;
7. stop the lifecycle;
8. generate the replacement receipt and postrun bindings from archived observations.

A failed post-start recipe invalidates final acceptance; the failed archive must be retained.

### 10.5 Final validation

Run final offline L2 against:

- the frozen candidate;
- the two seed archives;
- the validated replacement receipt;
- postrun runtime bindings;
- proof inventories;
- lifecycle archive.

PASS requires:

- exact frozen denominators;
- all cases and branches actively closed;
- all refs, families, and done_when rows closed;
- zero active non-ordinary closures;
- owner isolation `proven`;
- external I/O `proven`;
- one candidate manifest hash throughout;
- canonical seed 0/seed 25 closure bytes equal;
- both exact handoffs discharged;
- no signoff input.

---

## 11. File-by-file impact

### Harness and fixtures

| File | Change | Ordering |
|---|---|---|
| `v25/tests/test_c2_contract.py` | C-04 artifact loading; C-06 runtime binding validation; C-07 receipt CLI/graph and L2 recomputation; E proof validation; offline residual closure | C-04 before C-06; C-07 atomic with Rust receipt/evaluator |
| `v25/tests/fixtures/c2_contract/branch_arm_obligations.json` | Add exact extraction artifact | C-04 |
| `v25/tests/fixtures/c2_contract/function_ref_dependency_map.json` | Add exact extraction artifact | C-04 |
| `v25/tests/fixtures/c2_contract/independent_predicate_inventory.json` | Add exact extraction artifact | C-04 |
| `v25/tests/fixtures/c2_contract/recipe_row_handoff_map.json` | Add frozen potential-recipe-to-requirement/handoff catalog plus exact residual-selection rule | C-07b; freeze prerequisite |
| `v25/tests/fixtures/c2_contract/lifecycle_row_classification.json` | Add static lifecycle-capability/dependency map for ledger and proof requirement IDs; final residual status is post-freeze evidence, not this compile input | Offline-closure schema preparation |
| `v25/tests/c2_owner_isolation_inventory.py` | Add generator/checker | E-01 |
| `v25/tests/c2_external_io_inventory.py` | Add generator/checker | E-02 |
| `v25/tests/fixtures/c2_proof/owner_isolation_inventory.json` | Add deterministic generated inventory | E-01 |
| `v25/tests/fixtures/c2_proof/external_io_inventory.json` | Add deterministic generated inventory | E-02 |

### Rust harness

| File | Change | Ordering |
|---|---|---|
| `tests/c2_spine/evidence.rs` | Consume extraction artifacts; migrate closure input; mount receipt validator; replace proof stubs; emit canonical v2 closure | C-04, C-06, C-07, E |
| `tests/c2_spine/bindings.rs` and packet files | Replace legacy active bindings with schema-v2 declarations/statuses | C-06 |
| `tests/c2_spine/replacement_l3_receipt.rs` | New receipt/graph validator | C-07 |
| `tests/c2_spine.rs` | Mount `replacement_l3_receipt`; requires exact authorization amendment | C-07 prerequisite |
| `tests/c2_spine/support.rs` | Only shared canonical/archive helpers if required | As needed |
| `tests/c2_spine/cases_owner_flow.rs` and existing row-owning cases | Add public behavioral evidence cases and mutation controls | D/E |
| `tests/c2_l3_driver.rs` | Compile/fixture-only future lifecycle support; no activation offline | F only |
| `tests/test_sql_boundary.py` | Compile/fixture-only support and future receipt archive integration | F only |

### Rust production

| File | Change | Ordering |
|---|---|---|
| `src/dispatch.rs` | Mount new sibling modules; requires exact authorization amendment | S1 prerequisite |
| `src/dispatch/orphan.rs` | New scan/classification and terminal writer | S1/S2 |
| `src/dispatch/resume.rs` | New resume/prepared-missing planner | S3 |
| `src/dispatch/round.rs` | New single-owner round composition | S4 |
| `src/dispatch/fair.rs` | New fair scheduler | S5 |
| `src/dispatch/noio_gate.rs` | New inert strict NOIO gate | S6 |
| `src/dispatch/owner.rs` | Mount seam modules; preserve owner serialization; parity adaptations | Serial boundary |
| `src/dispatch/pending.rs` | Only additive mode/execution facts if required | S4–S9 |
| `src/main.rs` | Production host bootstrap | S8 protection revision |
| `src/registry.rs` | Ordinary registry discovery/revision validation | S8 protection revision |
| `src/lib.rs` | Minimal bootstrap exports | S8 |
| `src/plugins/tool.rs` | Executor-domain result propagation if required | S9 |
| `src/plugins/resource.rs` | Exact inspect and executor result projection | S9 |
| `src/db.rs`, `src/journal.rs`, `src/types.rs`, `src/clock.rs` | Reuse unchanged by default; any edit requires exact protection revision | Conditional only |

---

## 12. Risks and stop conditions

### Risks

- **Rust/Python semantic drift:** end-state equality is insufficient if read order, journal bytes, invocation count, or error classification differ.
- **Protected-file conflict:** requested seam changes may require identity repinning; never silently modify protected files.
- **Prepared-missing constructibility:** a helper fixture cannot establish a production constructor.
- **Manual rows:** schema support does not prove a production constructor exists; direct SQL seeding is inadmissible.
- **Fair scheduler false closure:** single-entry behavior cannot close fair rows.
- **NOIO false closure:** in-process exception or post-dispatch pause cannot substitute for prepared/pre-dispatch SIGKILL evidence.
- **Proof inventory incompleteness:** a generated inventory with omitted APIs or dependencies is invalid, not incomplete-but-green.
- **Lifecycle identity drift:** any candidate, profile, binary, registry, or fixture change after freeze invalidates previous evidence.
- **Artifact identity cycle:** final candidate hashes, run IDs, postrun bindings, and residual closure must never be written into the candidate tree; doing so makes the evidence self-invalidating.

### Immediate stop conditions

Stop implementation and request adjudication when:

1. a required path is not in the scoped authorization;
2. a Cargo manifest, SQL file, v24 reference, network policy, or frozen ledger edit is proposed;
3. a protected file requires modification without an exact protection revision;
4. branch direction, function-ref occurrence semantics, parent predicates, manual construction, terminal evidence sufficiency, or external-I/O permission is guessed;
5. a mutation witness cannot be produced;
6. a row can only be closed by owner ruling, relocation, signoff, compile-only evidence, synthetic projection, or historical receipt;
7. a fair row lacks distinguishable fair visitation;
8. a lifecycle row lacks an exact approved recipe;
9. PostgreSQL or lifecycle execution is requested before candidate freeze, post-freeze offline closure, and exact permit issuance;
10. a final receipt would depend on a future digest, dirty tree, or postrun artifact embedded at compile time;
11. the implementation needs `src/dispatch.rs`, `tests/c2_spine.rs`, a startup fixture, or post-freeze evidence output path not named by the then-current authorization;
12. the recipe catalog would need editing after residual derivation, or a proof cell has no typed lifecycle dependency representation.

Oracle adjudication remains binding for disputes. Settled rulings must not be reopened unless exact source evidence disproves them; any challenge must provide the source path, line range, source hash, and precise conflict.

---

## 13. Implementation order

1. Confirm exact authorization and protected-file status. Before production/harness implementation, obtain the amendment adding `src/dispatch.rs` and `tests/c2_spine.rs`; identify any startup-fixture paths needed by S8. Do not begin with production edits.
2. Install and validate the three WI-C-04 artifacts in both consumers.
3. Land C-06 schema-v2 declaration interfaces and migrate packet stores in disjoint files. Declarations remain candidate-relative and pending; no final candidate hash or run ID is available at this stage.
4. Land C-07a receipt validation, synthetic graph vectors, and L2 hardcode removal atomically across Rust and Python, including the `tests/c2_spine.rs` module mount.
5. Implement S1 and S2 together, because orphan classification controls terminal-writer admission.
6. Implement S3 and validate no-repeat resume plus the exact missing-state skip/no-op/residual semantics.
7. Implement the feature-independent owner stepping seam, then S4 and exact `RoundStats`.
8. Implement S5 fair orchestration over the S4 spine.
9. Implement S6 strict NOIO gate, including parked stop/release/resume transition tests, and retain single/fair journal distinctions.
10. Run S7 cross-scope tests; modify production code only if a gap is demonstrated.
11. Obtain the S8 protection/authorization revision, then implement host bootstrap using the existing approved-snapshot registry path.
12. Implement S9 parity packets one divergence at a time.
13. Generate E-01 and E-02 inventories after public production interfaces stabilize.
14. Add E-03 behavioral declarations, public-entry tests, and mutation-control definitions. Non-authoritative development runs may guide implementation but are not final candidate evidence.
15. Generate the static lifecycle dependency/capability map and the conservative potential-recipe catalog; obtain explicit pre-freeze approval of that catalog.
16. Run pre-freeze schema/vector validation, fake-boundary suites, compile checks, proof-inventory reconciliation, and dry closure validation. Any `violated` proof or implementation failure is fixed here.
17. Prepare any separately authorized compile-only lifecycle tooling.
18. Freeze the candidate manifest and repin identity.
19. Obtain exact post-freeze offline-evidence authorization for seed archives, hydrated runtime bindings, aggregate closure, residual map, and reports.
20. Run offline seed 0 and seed 25 against the frozen candidate; write raw candidate-bound outcome archives.
21. Run the single deterministic post-dual-run aggregator, hydrate runtime bindings, compare seed closure projections, close all non-lifecycle requirements, and derive typed lifecycle/proof/handoff residuals.
22. If offline closure is incomplete or any uncertainty remains, stop without requesting lifecycle authorization.
23. Request the exact detached lifecycle permit selecting only machine-derived residual recipes from the frozen catalog.
24. If and only if authorized, execute the single lifecycle.
25. Archive observations, create replacement receipt v2, validate postrun bindings and proof witnesses, and run final offline L2.
26. Publish PASS only if every conjunction is machine-true; otherwise preserve `incomplete_open` with exact residuals.
