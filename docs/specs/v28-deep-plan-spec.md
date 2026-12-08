# V28 Native EOS — Deep Plan Task Specification

*   **Author:** Xianliang Wu
*   **Status:** Ready for Deep Plan
*   **Date:** 2026-12-08
*   **Architecture reference:** `docs/designs/v28-native-eos-2026-12-08.md`
*   **Scope:** Planning only; no V28 implementation is authorized by this specification.

-------------------------------------------------------------------------------

## Overview

Produce an implementation-ready RepoPrompt Deep Plan for V28 Native EOS. The plan must turn the approved architecture into exact PostgreSQL DDL, command DTOs, transaction boundaries, V27 N1 composition-root wiring, test fixtures, and independently testable milestones.

The Deep Plan todo may write only planning and review artifacts plus the contract test named below. It must not create or modify `v28/**` implementation files.

## The Problem

The V28 architecture is approved, but implementation-level choices are intentionally not frozen in the design document. Without a Deep Plan, an implementation agent would have to choose schema types, API signatures, error mappings, lock order, fixture lifecycle, and test assertions independently. That would violate the repository's evidence and review discipline.

## Goals

1. Freeze the complete V28 schema, constraints, indexes, roles, and migration fingerprint.
2. Freeze every V28 command request/response DTO, canonical payload, idempotency key, expected revision/epoch, and error disposition.
3. Freeze the V27 N1 composition root using the actual existing constructors and methods.
4. Freeze the shared scratch PostgreSQL/V27 test fixture and all validation commands.
5. Split implementation into M1/M2/M3 milestones with exact files, tests, and done-when conditions.
6. Produce a plan that a fresh engineer can execute without making architectural choices.

## Non-Goals

- No `v28/**` implementation files.
- No V24/V27 production changes.
- No dependency installation, network access, provider calls, Git push, commit, or pull request during the Deep Plan todo.
- No generic Macro Kernel, LoopX runtime dependency, V26 spike promotion, or gnomon integration.
- No changes to the approved architecture's authority boundaries.

## Open Questions

The Deep Plan must answer these questions explicitly:

1. What are the exact DDL types, defaults, FKs, partial unique indexes, append-only triggers, and roles?
2. What are the exact command DTOs and canonical JSON encoding?
3. How is the V27 `RuntimeWorker(max_steps=16)` and `SessionControlAPI` composition constructed from existing classes?
4. How are `driving_generation`, `journal_ref`, request blob, and deterministic session id persisted and restored?
5. What are the exact test assertions for every negative vector?
6. How are export tests isolated to temporary repositories so generated `_eos/` files never enter the final diff?

## Critical User Journeys (CUJs)

### CUJ 1: Fresh Engineer Executes the Plan

*   **Given**: Only the approved V28 design and the Deep Plan are available.
*   **When**: A fresh engineer follows M1, M2, and M3 in order.
*   **Then**: Every file, schema, API, transaction, and test is determined without new architectural decisions.

### CUJ 2: Independent Reviewer Approves the Plan

*   **Given**: The Deep Plan and contract test are written.
*   **When**: A read-only reviewer checks the plan against the design and actual V24/V27 code.
*   **Then**: The reviewer can accept, reject with exact findings, or require bounded revisions without accessing chat history.

## Technical Plan

The Deep Plan must contain:

1. **Schema chapter**: full `v28` DDL, constraints, indexes, triggers, roles, migration version/fingerprint, and rollback boundaries.
2. **Command chapter**: every command signature, request fields, response envelope, canonical digest, idempotency receipt, expected revision/epoch, and error code.
3. **Transaction chapter**: lock order, short-transaction boundaries, `submitting` crash window, reclaim `quiescing` fence, usage settlement, and acceptance settlement.
4. **V27 adapter chapter**: exact imports and constructor calls for `RuntimeWorker(max_steps=16)`, `SessionControlAPI`, `recover_session(drive=True)`, poll/wait/cancel, and request/journal restoration.
5. **Fixture chapter**: `v28/tests/harness.py` lifecycle, scratch PG creation/teardown, schema load order, environment cleanup, and no-network guards.
6. **Test chapter**: file-by-file test inventory and exact assertions for all negative vectors.
7. **Milestone chapter**: M1 schema/claim, M2 dispatch/quota/V27, M3 evidence/gate/settlement/export, each with exact write scope and done-when.
8. **Closeout chapter**: README, conformance matrix, deviation ledger, path-scoped staging, commit, and later authorized push steps.

The plan must not modify the approved design to make implementation easier. Any required architecture change must stop and return a design revision request.

## Frozen V27/V24 Seam

The Deep Plan must bind to the actual existing N1 code, not an invented interface:

- `RuntimeWorker(driver, gateway, *, max_steps=16, ...)` owns the bounded pump; `max_steps` is a constructor attribute, not a `recover_session` argument.
- `SessionControlAPI(commands, queries, worker, *, endpoint="core")` has no `max_steps` parameter.
- Public methods are `start/poll/wait/cancel/steer/respond`; V28 uses only `start/poll/wait/cancel` plus `recover_session(principal, session_id, *, catalog=None, drive=False)`.
- `recover_session` returns a mapping containing `binding`, `recovery`, `send_before`, `send_after`, and `registration`; it does not return a `ResponseEnvelope` directly.
- `poll/wait` do not advance execution. `recover_session(drive=True)` invokes the existing bounded `RuntimeWorker.pump`.
- V27 N1 has no public `journal_ref` symbol. V24 `HostJournal` is a concrete execution-domain dependency; V28 may persist an opaque journal reference but must not claim that V27 reconstructs it automatically.
- V27 N1 has no complete public debt/drain/reconcile receipt. The plan must fail closed to blocked/debt when proof is unavailable.

## Alternatives Considered

### Alternative A: Deep Plan Freezes All Implementation Contracts

*   **Pros**: Matches the user's requested workflow; preserves review boundary; prevents implementer guesswork.
*   **Cons**: Requires an additional planning and review cycle.
*   **Decision**: Selected.

### Alternative B: Implement Directly from the Architecture Document

*   **Pros**: Faster start.
*   **Cons**: Leaves schema, DTO, fixture, and assertion choices to the implementer.
*   **Reason for Rejection**: Rejected because it violates the zero-decision implementation rule.

### Alternative C: Expand the Architecture Document Into Full DDL Now

*   **Pros**: One document contains everything.
*   **Cons**: Mixs architecture review with implementation detail and makes the design harder to audit.
*   **Reason for Rejection**: Rejected; Deep Plan is the correct artifact for implementation-level detail.

## Non-Functional Requirements

- No network, provider, dependency installation, commit, push, or PR during the Deep Plan todo.
- Validation is offline and uses only the Python standard library.
- The plan must cite actual V24/V27 files and line numbers for existing seams.
- The plan must not broaden write scope or modify V24/V27 production files.
- The contract test must fail if required plan sections or the Handoff Contract are missing.

## Additional Resources

- `docs/designs/v28-native-eos-2026-12-08.md`
- `docs/reviews/v28-egm-review-2026-12-08.md`
- `docs/reviews/v28-eos-loopx-oracle-verdict-2026-12-08.md`
- `v27/README.md`
- `v27/session/models.py`
- `v27/runtime/worker.py`
- `v27/adapters/contracts.py`
- `v24/kernel/README.md`
- `v24/kernel/contracts.py`

## Future Improvements

Implementation may begin only after the Deep Plan is independently reviewed and approved. Implementation milestones may then use the full V28 write scope under a separate authorization.

-------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

1. `docs/plans/v28-native-eos-deep-plan-2026-12-08.md` — create the full implementation-ready plan.
2. `docs/reviews/v28-deep-plan-review-2026-12-08.md` — create the independent review record.
3. `tests/test_v28_deep_plan_contract.py` — create or update the standard-library contract test.

No other files may be created or modified during this todo.

### Plan Contents

The plan must include the eight chapters listed in Technical Plan and must map every design requirement to a concrete file, DDL object, command, transaction, or test.

### Review Contents

The review must record:

- target plan SHA-256;
- verdict;
- checks performed;
- unresolved findings;
- whether implementation is authorized;
- exact required revisions, if any.

## Verification Plan

The sole validation argv is:

```json
[["python3", "-m", "unittest", "discover", "-s", "tests"]]
```

The test must verify:

1. This task specification has all required section headings.
2. The Handoff Contract is plan-only and uses the exact three-path write scope.
3. The validation command is `python3 -m unittest discover -s tests`.
4. No `v28/` implementation directory exists at handoff time.
5. The specification requires a separate semantic Deep Plan review before implementation.

The Deep Plan todo may extend this test to validate the generated plan and review artifacts, but it must not weaken the existing checks.

## Handoff Contract

This section is the machine-extracted contract for the EGM handoff. The clerk must copy these values without reinterpretation.

- Objective: Produce an implementation-ready RepoPrompt Deep Plan for V28 Native EOS without writing implementation code.
- Write Scope: `docs/plans/v28-native-eos-deep-plan-2026-12-08.md`, `docs/reviews/v28-deep-plan-review-2026-12-08.md`, `tests/test_v28_deep_plan_contract.py`
- Validation Commands: `python3 -m unittest discover -s tests`
- Risk Tier: low
- Suggested First Action: Read the approved V28 design and actual V27/V24 seams, then write the Deep Plan and contract test.

Acceptance criteria:

- DP1: The approved V28 architecture and EGM review are committed and referenced by this specification.
- DP2: This Deep Plan task specification is committed with the exact three-path write scope.
- DP3: The contract test passes with `python3 -m unittest discover -s tests`.
- DP4: No `v28/` implementation directory exists at handoff time.
- DP5: The pre-handoff review has verdict accept, matches this specification's SHA-256, and has no unresolved blocker or critical findings.
- DP6: The validation command is offline, standard-library-only, and allowlisted.
- DP7: The task requires a separate semantic review bound to the generated Deep Plan SHA-256 before implementation is authorized.
- DP8: The final handoff diff contains only the three exact write-scope paths and no staged, unstaged, or untracked `v28/**` or generated `_eos/` content.

## Acceptance to Check Mapping

- DP1: manual check that the architecture and EGM review files exist and are committed.
- DP2: manual check of this specification's Handoff Contract and exact write scope.
- DP3: test via `python3 -m unittest discover -s tests`.
- DP4: automated contract test `test_no_v28_implementation_directory`.
- DP5: manual review-record check for verdict, target specification hash, and zero open blocker/critical findings.
- DP6: manual check that the argv is offline and standard-library-only.
- DP7: manual check that DP7 and the Stop Conditions require a separate plan review before implementation.
- DP8: manual `git status --porcelain` plus staged/unstaged/untracked inspection against the frozen clean base.

Non-goals for the implementation:

- No implementation, no V24/V27 changes, no network, no dependency installation, no commit/push/PR.
- No architecture changes; required changes stop and return a design revision request.

Stop conditions:

- Stop if the plan would require writing outside the declared scope.
- Stop if actual V27/V24 code contradicts the approved architecture.
- Stop if a validation command must be changed or weakened.
- Stop if implementation choices cannot be frozen without an architecture decision.
