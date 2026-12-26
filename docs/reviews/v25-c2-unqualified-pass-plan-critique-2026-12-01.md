# v25 C2 Unqualified PASS Plan — Correctness and Completeness Critique

## Context and scope

Reviewed:

- `docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md`
- the generated-plan response in `prompt-exports/oracle-plan-2026-12-01-090137-v25-c2-final-closure-1552.md`
- targeted Rust/Python harness and production seams cited below.

This was a read-only correctness/completeness review. No implementation, test suite, PostgreSQL/lifecycle execution, commit, or push was performed. The failed other Oracle lane is not treated as evidence or as a defect.

## Baseline fidelity

The plan's appended **Implementation Specification** preserves the generated Oracle response except for the section title and expansion of abbreviated evidence paths. A direct diff found no dropped or weakened implementation requirement from that response. Consequently, there is no export-to-plan content-loss finding; the issues below are inherited by both documents or are omissions from both.

## Findings

### 1. Blocker — candidate-bound bindings are required before their candidate identity can exist

**Plan:** WI-C-06 requires every active binding to contain `candidate_hash` and both seed run IDs (`docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md:309-337`). E-03 and offline closure then require valid candidate-bound behavioral bindings before WI-F-01 freezes the candidate (`:868-952`, `:963-985`). The implementation order likewise puts C-06/E-03 before freeze (`:1159-1177`).

**Code:** candidate validation rejects a binding whose `candidate_hash` differs from the manifest (`v25/rust/crates/pump/tests/c2_spine/evidence.rs:2363-2368`). The manifest schema includes a clean-tree digest and file hashes, and its identity rules reject stale candidates (`v25/tests/fixtures/c2_contract/candidate_manifest_schema.json`, `identity_rules`). The binding packet files are themselves in that tree.

This creates two related cycles:

1. C-06 lands candidate-bound packets before the later S1–S9/E changes; each later source change makes those packets stale.
2. Finalizing an in-tree binding with the final manifest hash changes the tree digest and therefore changes that manifest hash. The plan supplies no fixed-point-free artifact boundary.

**Required correction:** separate **candidate-relative declarations** in the source tree from **post-freeze runtime binding records** outside it. Declarations may name obligation/test/public-entry/mutation requirements, but must remain pending until hydrated with a real manifest hash and run IDs. A schedulable order is: finish source and declarations → freeze manifest → run both offline seeds → generate candidate-bound bindings at explicitly authorized evidence paths → perform dual-seed aggregation/offline closure → request the lifecycle permit.

The current scoped authorization says candidate-specific future runtime paths require a future detached permit, while the plan requires those bindings before requesting that permit. The plan must therefore authorize post-manifest offline evidence paths earlier, or split an offline-evidence permit from the lifecycle permit. Leaving this implicit makes WI-C-06, E-03, offline closure, and WI-F-01 unschedulable as written.

### 2. Blocker — the proposed new Rust modules have no authorized compilation/mounting roots

**Plan:** it adds `src/dispatch/{orphan,resume,round,fair,noio_gate}.rs` and `tests/c2_spine/replacement_l3_receipt.rs`, but the file-impact and authorization lists omit both module roots (`docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md:1087-1136`).

**Code:** `v25/rust/crates/pump/src/dispatch.rs:1-2` declares only `owner` and `pending`; `v25/rust/crates/pump/tests/c2_spine.rs:3-55` explicitly declares every harness module and has no declaration for `replacement_l3_receipt`. Rust does not auto-discover these files merely because they exist.

Under the normal module layout, the new production modules will not be mounted and the receipt validator will not compile into the C2 driver. The scoped request separately forbids any unlisted file edit (`.oracle-inputs/c2-pass-plan/scoped_edit_authorization_request.json`, `forbidden_categories`).

**Required correction:** add `v25/rust/crates/pump/src/dispatch.rs` and `v25/rust/crates/pump/tests/c2_spine.rs` to the exact authorization/file-impact scope and declare the new modules there. The alternative is to keep the implementation in already authorized modules, but unspecified `include!`/path tricks are not a sound substitute. No Cargo manifest change is needed: the pump binary and C2 integration-test targets already exist.

### 3. High — schema-v2 closure needs a post-dual-run aggregator, not just per-seed emitter migration

**Plan:** C-06 requires `run_ids.seed0` and `run_ids.seed25` in each active binding; C-07/offline closure require canonical seed closures to be byte-equal (`docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md:309-337`, `:397-421`, `:900-952`). It does not define the runtime seam that supplies both seeds' outcomes to either closure producer.

**Code:** the Rust driver invokes `generate_closure(&seed_dir, &outcomes)` at the end of each individual seed process with only that process's outcomes (`v25/rust/crates/pump/tests/c2_spine.rs:140-149`). Schema-v2 validation expects both seed entries and looks up outcomes for each (`v25/rust/crates/pump/tests/c2_spine/evidence.rs:2394-2420`). Python L2 likewise executes seed 0 and seed 25 sequentially (`v25/tests/test_c2_contract.py:2228-2247`).

Seed 0 therefore cannot authoritatively validate seed-25 run evidence at its current emission point. Making each binding carry two run IDs does not solve the missing input.

**Required correction:** specify three distinct stages: (1) write raw, candidate-bound seed-0 and seed-25 outcome archives; (2) after both succeed, run one deterministic aggregator that validates cross-seed bindings and derives the two normalized seed closure projections; (3) compare those projections and emit final canonical closure. Define missing/corrupt/mismatched counterpart behavior as `invalid_evidence` or `incomplete_open`, never one-seed PASS. This aggregator should live in the existing harness/CLI rather than requiring a new Cargo target.

### 4. High — lifecycle residual classification cannot represent unproven proof cells

**Plan:** phase 5 derives lifecycle classification by walking open ledger leaves/dependencies. Its output schema has only `row_id`, `kind`, dependency/recipe references, and reason (`docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md:900-952`). Yet `offline_closure_complete` also depends on owner-isolation and external-I/O requirements, and E-01/E-02 allow some runtime witnesses to remain for rehearsal/final lifecycle (`:812-867`, `:930-943`).

An inventory proof cell such as `owner_isolation/<cell_id>` or `external_io/<boundary_id>` is not necessarily a frozen ledger row. The proposed classifier can therefore walk zero open ledger leaves while a proof remains `not_proven`, without producing any lifecycle recipe obligation for that proof. The receipt's exact recipe-row set does not fill this gap unless proof-cell coverage is explicitly mapped.

**Required correction:** make residual dependencies typed requirement IDs, for example `ledger:<obligation_id>`, `proof:owner_isolation:<cell_id>`, `proof:external_io:<boundary_id>`, and `handoff:<handoff_id>`, in the existing classification/map artifacts. Require every `not_proven` proof cell either to have an approved lifecycle recipe/witness or to keep `offline_closure_complete=false`. A `violated` proof is a pre-freeze implementation failure, not a lifecycle-dependent residual. Add the falsifier: all ledger rows closed plus one unmapped `not_proven` proof cell must not report offline closure complete.

### 5. High — S3 names `prepared_missing` but never defines its observable or admissible constructor

**Plan:** the execution index promises “exact terminal, ready, claimed, missing behavior,” while S3 says not to manufacture a prepared-missing production row. Its done-when list omits prepared-missing altogether (`docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md:193-198`, `:555-590`). It is also ambiguous whether “missing” means a missing DB effect, a missing journal `effect_prepared`, or a missing started record.

**Code:** Python `_resume_prepared` silently continues when `host_effect` returns an error and returns `_NOTHING` if no other prepared entry is usable (`v24/host/worker.py:858-862`, `:899-900`). Rust `HostJournal::prepared_without_dispatch` can enumerate only IDs derived from existing `effect_prepared` records (`v25/rust/crates/pump/src/journal.rs:812-817`). Thus the code does not supply a general typed `prepared_missing` result or a constructor for a journal-prepared/DB-missing row.

**Required correction:** adjudicate each missing sense separately and specify its caller-visible result, stats/progress, journal writes, and retry behavior. If the Python error/missing-DB path is the intended row, the simpler parity behavior is skip/no-write/no-progress, not a newly invented typed outcome. Identify a contract-permitted production/fault-injection constructor; if none exists, keep the affected rows explicitly open/residual. The current wording neither implements the catalog's typed-outcome phrase nor proves Python-equivalent skip behavior.

### 6. High — the proposed owner round/NOIO composition is not available in the production API, and parked-stop behavior is unspecified

**Plan:** S4 proposes sibling orchestration modules using `Pump<Idle>`, `Begun`, `InFlight`, and `Stopped`; S6 requires a pause after durable prepare but before `dispatch_started`, captured-callable creation, or invocation (`docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md:592-625`, `:681-718`). S8 then depends on that composition for the production executable.

**Code:** `Begun` is private to `owner.rs` (`v25/rust/crates/pump/src/dispatch/owner.rs:239-251`). The public pausable `begin_prepared` method is gated by `#[cfg(feature = "gate-fake")]`; the always-available `run_prepared` calls `begin_prepared_inner` and proceeds through execution without exposing the required park boundary (`:721-790`). Consequently, a new sibling `round.rs` cannot simply compose the named states, and a `live-http` production build cannot use the current public stepping method.

S6 also tests release but not stop/cancellation while parked, release-versus-stop races, dropping the owner, or fresh-owner resume. Those cases determine whether a stopped gate can later invoke work or inject a finish.

**Required correction:** choose and specify one production seam: either an owner-internal gate around `begin_prepared_inner`, or a deliberately scoped, feature-independent stepping API used by `round.rs`. State S8's feature set and compile-check the selected production topology offline. Add a transition table for `parked → release`, `parked → stop/cancel`, `parked → drop/SIGKILL → resume`, and `release/stop race`; stop must not become success, release-after-stop must not invoke, and restart must follow S3 without repeat execution.

### 7. High — the exact recipe map is scheduled before the residuals and approval needed to finalize it

**Plan:** implementation step 4 lands C-07 and its exact `recipe_row_handoff_map.json`; lifecycle rows are not machine-derived until step 15, proof inventories land at step 13, and freeze occurs at step 17 (`docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md:1159-1177`). C-07 nevertheless promises an exact recipe-row set (`:366-421`), and offline closure requires exact **approved** lifecycle dependencies before the detached permit is requested (`:930-985`).

If the map is residual-only, it cannot be finalized at step 4. If it is a full potential-recipe catalog, the plan does not say how extra recipes are excluded from the one lifecycle. Editing the in-tree map after classification also reopens the candidate-identity problem in finding 1. Finally, “approved before offline closure” versus “permit after offline closure” leaves the approval event undefined.

**Required correction:** split C-07 into (a) schema/vector validator with synthetic miniature fixtures and (b) final candidate recipe-map generation after ledger and proof residuals are known but before manifest freeze. Name the approval authority and event for the recipe catalog separately from the later detached lifecycle permit, or move the relevant completion predicate after the permit. Define whether the catalog is residual-only or a superset with an exact selection rule.

### 8. Medium — S8 introduces a second registry-discovery format instead of using the existing approved-snapshot seam

**Plan:** S8 requires discovery of descriptors from a deployment-configured registry root, ambiguity rejection, and digest/path validation (`docs/plans/v25-c2-unqualified-pass-development-2026-12-01.md:742-797`). No directory format or selection rule is specified.

**Code:** the existing authority boundary is a canonical, digest-bound registry snapshot: `ApprovedSource::capture` validates raw bytes/digest/revision (`v25/rust/crates/pump/src/registry.rs:249-269`), `RegistryRevision::validate` validates entries (`:905-918`), and `Registry::initial` installs the validated revision (`:1145-1153`). The backend launcher deliberately has no registry/JSON functionality and offers no alternative discovery contract (`v25/rust/crates/backend-launcher/src/main.rs:1-2`).

A new root-walking descriptor format would duplicate approval semantics and expand the implementation surface; the task requires ordinary external registry discovery, not necessarily a new directory protocol.

**Required correction:** use the simpler existing design unless contract evidence requires otherwise: the versioned startup document names one external registry snapshot path plus expected digest/revision; the host reads it and calls `ApprovedSource::capture`/`Registry::initial`, adding only path/permission checks. If multiple snapshots must be supported, specify the exact selection rule rather than “reject ambiguity.”

S8 also needs to define the startup document's single/fair roster, round/budget termination, sanitized status/exit behavior, and shutdown path. Otherwise “run single or fair rounds” has no deterministic completion or testable cancellation contract. Any new startup fixture path must be added to the scoped authorization.

## Material decisions that change implementation order

1. **Which binding artifacts are source declarations versus post-freeze runtime evidence, and which permit authorizes the latter's paths?** This determines whether C-06/E-03 can start as migration work and when authoritative offline closure can run (findings 1 and 3).
2. **What exactly is each `prepared_missing` row's observable and constructor?** The answer selects skip parity, a typed outcome requiring adjudication, or an unavoidable residual (finding 5).
3. **How are proof-cell residuals represented and who approves the final recipe catalog before the lifecycle permit?** This determines whether proof/runtime witnesses fit the single lifecycle (findings 4 and 7).
4. **Which production feature set and owner stepping/gate API are authoritative?** This determines S4/S6/S8 ordering and whether the current fake-only step API must be replaced rather than reused (finding 6).
5. **Is ordinary registry discovery the existing single approved snapshot, or is a multi-snapshot directory actually contract-required?** The existing snapshot design removes a substantial unspecified subsystem (finding 8).

## Recommended resolution order

Resolve the artifact/identity boundary first, then add the missing module roots and dual-seed aggregation seam. Next adjudicate prepared-missing and the production NOIO/cancellation API. Only after ledger **and proof-cell** residuals are representable should the final recipe map be generated and approved. S8 should reuse the approved-snapshot registry path unless new contract evidence disproves that simpler design.
