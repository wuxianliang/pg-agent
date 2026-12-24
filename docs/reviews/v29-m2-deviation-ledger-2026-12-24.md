# V29 M2 deviation ledger

日期：2026-12-24。范围：M2 Cordis Ports — Real Authority Slice。M2 是有范围交付，不是 G2/G2-Core 关闭。

## D-M2-01 (severity C, open): Driver `prepare` is partial

**Finding.** `SqlCordisDriverPort.prepare` proves real `g4v2` model/tool claim, one-winner competition, no-work/refused and projection-only recovery handoff. It does not prove provider send, V25 permit/owner wiring, descriptor-bearing claims, other effect kinds or scanner integration.

**Evidence.** Final gate `v29/tests/test_m2_driver_port.py`: static 258 / live 187, exit 0. Live `deferred` remains unreachable for model/tool claims because frozen `barrier_ready` currently returns true; the closed-response/no-handle branch is covered by static injection.

**Disposition.** Keep `prepare = partial`. Descriptor-bearing claims fail closed as `unsupported`; projection-only recovery never returns a dispatch. Closing this deviation requires a separate production V25 owner integration slice.

## D-M2-02 (severity C, open): Driver `finish` is typed legacy-only

**Finding.** `finish` accepts only an actual `ExecutionResult` in an explicitly enabled legacy/no-V25 lane. It maps `responded_ok` to success, `responded_error` to failure and `send_uncertain` to unknown. `known_not_sent` is rejected with zero settlement and the handle is permanently consumed.

**Evidence.** The final driver gate covers typed result validation, immutable private handle authority, stale/foreign/consumed handles, commit-unknown quarantine with independent durable readback, real model/tool settlement and known-not-sent remaining claimed.

**Disposition.** Keep `finish = partial`. Production V25 durable-result finish and projection-only finish remain outside M2; they must use the existing GC-08 authoritative projector, not this legacy bridge.

## D-M2-03 (severity C, open): run-level owner-lane isolation is a trusted deployment assertion

**Finding.** The legacy-finish lane is now immutable and copied into each private handle record, and settlement performs SQL no-obligation rechecks. Nevertheless, the bridge cannot objectively prove that a deployment never mixes projection-owner and legacy-owner settlement for the same run. There is no composition-root attestation mechanism in this slice.

**Disposition.** Recorded boundary, not hidden. The constructor opt-in is the trusted deployment assertion. Do not describe it as cryptographic or independent proof. A production V25 owner integration slice must close this with real wiring.

## D-M2-04 (severity C, recorded): Query scope is deliberately minimal

**Finding.** `SqlQueryPort` exposes only `command_receipt` and `current_run`. Existing table-level SELECT grants are not RLS and cannot support a general resource ACL claim.

**Evidence.** Final `v29/tests/test_m2_query_port.py` static 603 / live 61 proves trusted subject binding, in-predicate visibility, byte-identical missing/denied responses, current-run successor behavior, ordered row-state zero-mutation evidence and observer write denial.

**Disposition.** Recorded scope, not a defect. General scope/fiber/episode/contribution/pin/run queries require a separate contract and authorization design.

## D-M2-05 (severity C, recorded): M2 does not close G2 port-protocol coverage

**Finding.** M2 delivers real implementations and gates, but the original G2 receipt binds only eight G2 gates. The normative `G2-PORT-PROTOCOLS` row therefore remains `not_run` until M1 cross-coverage explicitly binds the new evidence or a G2-owned gate is added.

**Disposition.** Do not rewrite the G2 matrix row in M2-E. M2 evidence is available for a later coverage-contract decision.

## D-M2-06 (severity C, recorded process deviation): integration order and premature closeout

**Finding.** Requested integration order was serial M2-B → M2-C → M2-D → M2-E. In practice, a failed RepoPrompt orchestration line and a parallel implementation line caused deviations:

- M2-B test-only correction `6fc23de` landed after initial M2-C commit `40fad69`.
- M2-D initial commit `5eaf93f` passed its then-current nominal gates but Oracle review found production correctness blockers.
- Initial M2-E documentation commit `1ea26a6` was created before those corrective reviews completed, included premature pass counts, and also modified the plan file status line outside the originally exclusive M2-E write set.

**Disposition.** Do not rewrite local history. The technical defects were corrected serially in `972bf95`/`6d52d99` (Session) and `7a04c45`/`0c0e2ce`/`f198b9c` (Driver). The final matrix and this ledger replace premature evidence with actual final commands/counts. The plan-file status-line inclusion is recorded here as a process deviation; no frozen SQL, Protocol, migration, ACL or protective denominator was changed.

## Execution note

RepoPrompt Deep Plan produced the implementation plan. M2-A/B/C/D initial implementations were locally committed without push. Subsequent coordinator/Oracle review required corrective remediation rather than accepting nominal green gates. Final scoped acceptance is based on the corrected commit chain and fresh evidence recorded in `v29-m2-conformance-matrix-2026-12-24.md`; committed intermediate state alone was never treated as acceptance.
