# V28 Native EOS — Implementation Handoff Specification

*   **Author:** Xianliang Wu
*   **Status:** Ready for implementation handoff
*   **Date:** 2026-12-08
*   **Architecture authority:** `docs/designs/v28-native-eos-2026-12-08.md`
*   **Architecture review:** `docs/reviews/v28-egm-review-2026-12-08.md`
*   **Oracle verdict:** `docs/reviews/v28-eos-loopx-oracle-verdict-2026-12-08.md`

-------------------------------------------------------------------------------

## Overview

Implement V28 Native EOS according to the approved architecture. The implementation must start with a RepoPrompt Deep Plan that freezes full DDL, command DTOs, transaction boundaries, V27 N1 composition, fixtures, and tests. No implementation code may be written until that Deep Plan is independently reviewed and accepted.

## The Problem

pg-agent has a validated execution stack but lacks a PostgreSQL-native development control plane. V28 must manage Epic, Spec, Card, Development Claim, PathClaim, Gate, Evidence, Quota, DispatchIntent, and V28 ExecutionReceipt without creating a second execution authority or depending on file-based EOS/LoopX state.

## Goals

1. Implement the V28 domain model and PostgreSQL schema exactly as frozen by the approved Deep Plan.
2. Use CAS, fencing, append-only events, command receipts, and deterministic V27 session identity.
3. Integrate with V27 N1 `SessionControlAPI` without modifying V24/V27 production files.
4. Separate usage settlement from acceptance settlement and preserve unknown debt.
5. Implement explicit EvidenceRef, Gate, waiver, quiescence, and `_eos/` export boundaries.
6. Deliver M1/M2/M3 as independently testable milestones.

## Non-Goals

- No generic Macro Kernel, Goal/WorkItem dual model, or research/ops Profile.
- No LoopX runtime dependency, V26 spike promotion, or gnomon core integration.
- No V24/V27 production changes.
- No automatic verification runner, projection rebuild, large-file artifact store, GC, compression, or multi-host support.
- No implementation before Deep Plan approval.

## Open Questions

The Deep Plan must resolve all implementation-level questions:

1. Exact DDL, constraints, indexes, roles, and migration fingerprint.
2. Exact command DTOs, canonical payloads, error codes, and receipt/event schemas.
3. Exact V27 N1 constructors and method signatures.
4. Exact scratch PG/V27 fixture lifecycle and environment cleanup.
5. Exact assertions for every negative vector.
6. Exact export isolation and final-diff boundaries.

## Critical User Journeys (CUJs)

### CUJ 1: Approved Plan to Implementation

*   **Given**: The approved V28 architecture and an accepted Deep Plan.
*   **When**: Orchestrate executes M1, M2, and M3.
*   **Then**: Each milestone is independently tested, reviewed, documented, committed, and pushed.

### CUJ 2: Single Card Closed Loop

*   **Given**: An active Epic, approved Spec revision, and ready Card.
*   **When**: An agent claims, dispatches, drives, submits evidence, passes Gate, and settles.
*   **Then**: Card completion is durable, quota is settled once, unknown is preserved, and `_eos/` can be exported.

## Technical Plan

The approved architecture is authoritative. The Deep Plan must freeze:

1. Full PostgreSQL schema and migration.
2. All V28 command APIs and transaction boundaries.
3. V27 N1 adapter and composition root using actual existing signatures.
4. Shared scratch PG/V27 test harness.
5. Exact test inventory and negative assertions.
6. M1/M2/M3 file boundaries and done-when conditions.
7. README, conformance matrix, deviation ledger, and closeout steps.

The implementation must preserve these invariants:

- V28 control state is PG-authoritative.
- V24 remains execution authority.
- V27 poll/wait does not advance execution; bounded drive uses `recover_session(drive=True)`.
- `submitting` is durable before V27 start.
- All claim-release paths share the quiescence gate.
- Usage settlement and acceptance settlement are separate.
- Gate completion requires passed or valid waived results for the current GateInput.
- Unknown is never auto-retried or silently released.

## Alternatives Considered

### Alternative A: Native EOS with LoopX-Inspired Control Mechanics

*   **Pros**: Matches Oracle verdict and user goal; avoids dual state; PG-native.
*   **Cons**: Requires implementing quota, fencing, receipt, and settlement semantics.
*   **Decision**: Selected.

### Alternative B: Generic Macro Kernel + EOS Profile

*   **Pros**: Potential future reuse.
*   **Cons**: Premature abstraction and dual mapping risk.
*   **Reason for Rejection**: Rejected by Oracle and author.

### Alternative C: File-Based EOS Port

*   **Pros**: Reuses existing EOS code.
*   **Cons**: Retains file locks and non-transactional authority.
*   **Reason for Rejection**: Rejected because V28 must be PostgreSQL-native.

## Non-Functional Requirements

- No external IO inside database transactions.
- No network/provider access in tests.
- All validation uses the shared scratch fixture and locked dependencies.
- All list queries are bounded.
- All writes are idempotent and fenced.
- Generated `_eos/` test output stays in temporary repositories and out of the final diff.
- Each milestone updates README, conformance matrix, and deviation ledger before commit/push.

## Additional Resources

- `docs/designs/v28-native-eos-2026-12-08.md`
- `docs/reviews/v28-egm-review-2026-12-08.md`
- `docs/reviews/v28-eos-loopx-oracle-verdict-2026-12-08.md`
- `v27/README.md`
- `v27/session/models.py`
- `v27/runtime/worker.py`
- `v24/kernel/README.md`
- `v24/kernel/contracts.py`

## Future Improvements

Multi-Card scheduling, gnomon draft integration, V25/V26 production adapters, large artifact storage, projection rebuild, and multi-host operation are deferred.

-------------------------------------------------------------------------------

## Detailed Implementation Plan

The Deep Plan must create `docs/plans/v28-native-eos-deep-plan-2026-12-08.md` and `docs/reviews/v28-deep-plan-review-2026-12-08.md` before any `v28/**` implementation file is created.

The implementation file list and M1/M2/M3 split are defined in the approved architecture. The Deep Plan may refine file names but must not broaden scope or change authority boundaries.

## Negative Vectors and Required Assertions

| Vector | Required assertion |
|---|---|
| Concurrent Card claim | Exactly one active Development Claim; loser receives `card_claimed`; one event/receipt pair. |
| Cross-Epic PathClaim conflict | Second claim receives `path_conflict`; only one PathClaim exists. |
| Release/block with active dispatch | `quiescence_required`; PathClaim remains; no new owner can claim. |
| Same request key/payload | `replay`; no second event or external effect. |
| Same request key/different payload | `conflict`; zero writes. |
| Different keys/concurrent dispatch | One non-terminal DispatchIntent; one quota hold; one V27 start call. |
| Crash after `submitting` | Session id unchanged; quota held; recovery produces no second send. |
| Paused Epic | `paused`; no reservation, dispatch, event, or spend. |
| Timeout/connection loss | Intent `unknown`; quota held; send count remains one. |
| Duplicate usage settlement | Second call replays; exactly one QuotaEvent. |
| Gate failure | Card not done; known consumption still spent. |
| Waiver | Valid current waiver satisfies Gate; unauthorized/stale waiver returns `waiver_invalid`. |
| Spec/base/head/Evidence change | Prior GateResult becomes stale. |
| V24 bypass | Static inventory finds no HostDB import, V24 DML, or arbitrary SQL. |
| Export isolation | Generated `_eos/` exists only in temporary test repo and never appears in final diff. |

## Verification Plan

The authoritative validation commands are:

```text
uv run --frozen --no-sync python v28/tests/test_inventory.py
uv run --frozen --no-sync python v28/tests/test_contracts.py
uv run --frozen --no-sync python v28/tests/test_state_machine.py
uv run --frozen --no-sync python v28/tests/test_storage.py
uv run --frozen --no-sync python v28/tests/test_vertical_slice.py
```

The Deep Plan must also preserve the exact negative-vector assertions and scratch fixture lifecycle from the architecture.

## Handoff Contract

This section is the machine-extracted contract for the EGM handoff. The clerk must copy these values without reinterpretation.

- Objective: Implement V28 Native EOS according to the approved architecture, starting with a RepoPrompt Deep Plan and proceeding to Orchestrate only after independent plan approval.
- Write Scope: `v28/**`, `docs/plans/v28-*.md`, `docs/reviews/v28-conformance-matrix-2026-12-08.md`, `docs/reviews/v28-deviation-ledger-2026-12-08.md`, `tests/test_v28_deep_plan_contract.py`
- Validation Commands:
  - `uv run --frozen --no-sync python v28/tests/test_inventory.py`
  - `uv run --frozen --no-sync python v28/tests/test_contracts.py`
  - `uv run --frozen --no-sync python v28/tests/test_state_machine.py`
  - `uv run --frozen --no-sync python v28/tests/test_storage.py`
  - `uv run --frozen --no-sync python v28/tests/test_vertical_slice.py`
- Risk Tier: high
- Suggested First Action: Run RepoPrompt Deep Plan only. Do not create or modify `v28/**` implementation files until the plan is independently accepted.

Acceptance criteria:

- A1: V28 authoritative control state is stored in PostgreSQL and does not depend on Markdown/JSONL/local journal for control recovery.
- A2: V28 does not write V24 tables directly or create a second worker, queue, scheduler, or execution claim.
- A3: Development Claim and PathClaim concurrency fail closed with CAS/fencing and quiescence.
- A4: DispatchIntent has durable `submitting`, deterministic V27 session identity, single-active constraint, request blob, journal reference, and recovery command.
- A5: V27 N1's six-verb contract is not redefined; V28 uses only `start/poll/wait/cancel` plus `recover_session(drive=True)` and does not modify V27.
- A6: Usage settlement is separate from acceptance settlement; unknown is never auto-retried or silently released.
- A7: Gate completion requires passed or valid waived results for the current canonical GateInput.
- A8: All claim-release paths enforce the same quiescence gate.
- A9: All five validation commands exit 0 and every assertion in Negative Vectors and Required Assertions passes.
- A10: The final diff stays within scope, updates required closeout artifacts, and does not modify V24/V27 production files.

## Acceptance to Check Mapping

- A1: manual review of PostgreSQL authority and control-recovery evidence.
- A2: static inventory plus manual architecture review.
- A3: automated concurrency/fencing tests.
- A4: automated dispatch crash/recovery tests.
- A5: automated V27 adapter contract tests and manual code-citation review.
- A6: automated usage/acceptance settlement and unknown tests.
- A7: automated GateInput/waiver/stale tests.
- A8: automated quiescence release-path tests.
- A9: all five validation commands.
- A10: manual final-diff and closeout-artifact review.

Non-goals for the implementation:

- No generic Macro Kernel, LoopX runtime dependency, V26 spike promotion, or gnomon core integration.
- No automatic verification runner, projection rebuild, large-file artifact store, GC, compression, or multi-host support.
- No implementation before Deep Plan approval.

Stop conditions:

- Stop if implementation would require V24/V27 production changes outside scope.
- Stop if the pinned V27 N1 tests fail or deterministic recovery requires automatic retry.
- Stop if a validation command must be weakened, removed, or replaced.
- Stop if the work requires network/provider access during tests or a second runtime authority.
