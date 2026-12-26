# v25 M1/B1 r18f FULL1 — terminal A4 witness-control failure

Observed by coordinator at 2026-11-18 22:31 +08:00. **FULL1 FAIL; B1 UNVERIFIED; M1 INCOMPLETE.** The run has terminated; waiting longer cannot produce a success result.

## Runtime result

Lane: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-full1-release-01/lanes/full1`.

`run-01/owner/command-result.json` records elapsed 4,314.041268958999 seconds (about 71.9 minutes), exit 1, `first_failure=null`. It was written at approximately 22:06:45. The owner PID 58119 is no longer present. There are 4,752 guardian heartbeats, ending with `004751.json`; the final launch-log progress is `commands_started=278`.

`run-01/guardian/batch/result.json` records:

- `status=FAIL`, `exit=1`.
- `reason=a4_witness_control_reason:parameters-lf-True`.
- `compiled=true`, `fixture_launch_attempted=false`, `pg_completed=false`.
- `b1_acceptance=false`, `business_pass=false`, `B3_qualification=NOT_GRANTED`, `m1_complete=false`.

The root-owned validator rejected the terminal result at `postflight.original_outer_terminal`; its failure is an `AssertionError` with `actual_exit=1`. There is no owner completion record. Guardian launcher failure is `ContractError / b1_guardian_batch_failed`. This is an observed test/control failure, not r18d's parent-loss interruption.

## Cleanup and source integrity

Guardian `outer-result.json`: `exit=1`, `classified_exit=1`, `error=null`, `cleanup.abort=false`, `all_registered_gone=true`, no cleanup errors or signals, no unresolved discovery. The direct worker was reaped and its group was gone.

Owner cleanup likewise reports its guardian reaped/group gone, no errors/signals, and no first monitor failure. `nested-terminal-independent-recheck.json` records `expected_count=278`, `failed=false`, `errors=[]`. `registered-process-terminal.json` contains 281 groups, all `state=false` with no errors. These are cleanup and terminal-evidence facts, not business acceptance.

Coordinator rehashed all 752 source rows after termination: zero size/hash differences. Aggregate remains `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`; regression remains `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. No source edits, staging, commit, push, retry or evidence cleanup occurred.

## A4 evidence and diagnosis limit

`batch/a4-e11-entry-before-source-controls.json`, written immediately before failure, records `clean=true`, `dirty=[]`, `native_matches=true`, writer inactive/unlocked/nonfatal, normal trace/profile and other observed entry predicates. Thus the added entry preflight itself passed.

The first SQL-witness sample directory has only `input-log` and `a4-server-log.txt`: both 5,945 B, SHA-256 `8ce5e711c4ef76f604e3f83a3595903700e08194d808b7f3fbae72e7578d847f`. No `a4-sql-observations-before-validation.json` exists. `b1-phase-facts/a4-begin.json` exists; the PG fixture was not attempted.

In frozen `v25/harness/m1_a4_contracts.py:959-966`, the valid sample calls `A4Witness.finish()`, catches its `ContractError`, and replaces the original reason with `a4_witness_control_reason:<label>` because no failure is expected for this sample. The saved final result therefore does not reveal the underlying reason. The label and synthetic input bytes match the older r18c failure, but that does not prove the underlying causes are identical.

The r18d producer-order change and clean entry preflight did not eliminate this failure in the full run. Do not claim the previously hypothesized copy-order contamination has been proven. The first E11 writer now precedes copy-order controls, and the new entry observation is clean; any new diagnosis must explain those facts.

## Disposition and next diagnostic boundary

This run-01 is consumed; preserve it and its package byte-for-byte. No in-lane retry. Do not invoke PREPARE or the launcher again.

The next step is a bounded offline diagnosis in a new private evidence directory: preserve the frozen modules; reconstruct the exact first synthetic sample and minimal witness object from existing inputs, call the original `A4Witness.finish()` without the outer label-masking wrapper, and capture the actual exception and traceback. Compare clean-process behavior with the full worker's relevant prior state if needed. Any instrumentation or proposed source repair must be presented with evidence before altering qualified source; `m1_b1_regression.py` remains frozen. A repair would need a new qualified source/revision and new independent admission, not a replay of this failed run.

Independent terminal/failure review completed: `docs/reviews/v25-m1-b1-r18f-full1-failure-independent-review-2026-11-18.md`. It confirms B1 FAIL / M1 INCOMPLETE, intact registered-process cleanup evidence, no PG fixture launch, and an unresolved masked underlying A4 exception. It further notes that missing observation JSON narrows failure to after server-log creation and before observation publication, but does not prove a particular E11 guard failed; parsing/record construction must also be considered. No successful B1 acceptance is claimed by this record.
