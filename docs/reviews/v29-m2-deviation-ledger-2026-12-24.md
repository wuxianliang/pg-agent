# V29 M2 deviation ledger

日期：2026-12-24。范围：M2 Cordis Ports — Real Authority Slice。M2 是有范围交付，不是 G2/G2-Core 关闭。

## D-M2-01 (severity C, open): Driver `prepare` is partial

**Finding.** `SqlCordisDriverPort.prepare` proves real `g4v2` model/tool claim, one-winner competition, no-work/refused and projection-only recovery handoff. It does not prove provider send, V25 permit/owner wiring, descriptor-bearing claims, other effect kinds or scanner integration.

**Evidence.** `v29/tests/test_m2_driver_port.py` static 123 / live 74 cases. Live `deferred` is unreachable for model/tool claims because frozen `barrier_ready` currently returns true; the closed-response/no-handle branch is covered by static injection.

**Disposition.** Keep `prepare = partial`. Descriptor-bearing claims fail closed as `unsupported`; projection-only recovery never returns a dispatch. Closing this deviation requires a separate production V25 owner integration slice.

## D-M2-02 (severity C, open): Driver `finish` is typed legacy-only

**Finding.** `finish` accepts only an actual `ExecutionResult` in an explicitly enabled legacy/no-V25 lane. It maps `responded_ok` to success, `responded_error` to failure and `send_uncertain` to unknown. `known_not_sent` is rejected with zero settlement and the handle is permanently consumed.

**Evidence.** `v29/tests/test_m2_driver_port.py` covers typed result validation, stale/foreign/consumed handles, commit-unknown quarantine, real model/tool settlement and known-not-sent remaining claimed.

**Disposition.** Keep `finish = partial`. Production V25 durable-result finish and projection-only finish remain outside M2; they must use the existing GC-08 authoritative projector, not this legacy bridge.

## D-M2-03 (severity C, recorded): Query scope is deliberately minimal

**Finding.** `SqlQueryPort` exposes only `command_receipt` and `current_run`. Existing table-level SELECT grants are not RLS and cannot support a general resource ACL claim.

**Evidence.** `v29/tests/test_m2_query_port.py` static 603 / live 61 cases prove trusted subject binding, in-predicate visibility, byte-identical missing/denied responses, current-run successor behavior, zero writes and observer write denial.

**Disposition.** Recorded scope, not a defect. General scope/fiber/episode/contribution/pin/run queries require a separate contract and authorization design.

## D-M2-04 (severity C, recorded): M2 does not close G2 port-protocol coverage

**Finding.** M2 delivers real implementations and gates, but the original G2 receipt binds only eight G2 gates. The normative `G2-PORT-PROTOCOLS` row therefore remains `not_run` until M1 cross-coverage explicitly binds the new evidence or a G2-owned gate is added.

**Disposition.** Do not rewrite the G2 matrix row in M2-E. M2 evidence is available for a later coverage-contract decision.

## Execution note

RepoPrompt Deep Plan produced the implementation plan. RepoPrompt Orchestrate completed M2-A before hitting the approved D-G2-17 prerequisite; after that fix, M2-B completed in RepoPrompt, while M2-C/D were completed by focused implementation agents after the orchestration model route failed. All slices were independently re-run and reviewed by the coordinator before commit. This process note does not change technical coverage.
