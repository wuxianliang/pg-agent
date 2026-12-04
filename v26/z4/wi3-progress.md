# Z4 WI3 progress checkpoint

## CTRL-EPOCH-MANUAL hard-cap incident (before destructive rows)

During the first formal control batch, `CTRL-EPOCH-MANUAL` stalled: the scratch backend remained a 100%-CPU `SELECT` for more than four minutes despite the pre-registered 1000 ms hard cap, and the matrix output stopped at `[matrix] start CTRL-EPOCH-MANUAL` with no row recorded. The scratch backend was verified as a child of the disposable copied scratch postmaster before cleanup; the invalid run was then cleaned up. No data-bearing PostgreSQL instance was involved.

Root-cause review found two distinct defects:

1. Harness defect: potentially nonterminating guest calls were executed through synchronous `exec_sql`, so the runner could not enforce the hard cap, preserve partial evidence, or perform validated scratch cleanup.
2. Harness/probe implementation defect: `z4_manual_epoch_spin` incremented the engine epoch before `invoke_component` installed the fresh-store epoch deadline. The registry requires deadline installation followed by one manual increment immediately before the typed call. Therefore the stall is not clean candidate evidence for the pre-registered manual-epoch operation.

Fixes applied before continuing:

- `z4_manual_epoch_spin` now passes a manual-increment flag into `invoke_component`; the increment occurs after `store.set_epoch_deadline(...)` and before instantiate/typed call.
- `cargo check --offline --all-targets` after the extension fix exited 0.
- `matrix_runner.py` now has `hard_capped_statement(...)`, using `AsyncStatement`, a hard wait cap, observer `pg_cancel_backend`, and validated scratch-backend SIGKILL only as cleanup after cap/cancel failure.
- `CTRL-EPOCH-MANUAL` and `CTRL-EPOCH-TICKER-BASELINE` now use that hard-capped path. Timeout is candidate-relevant `fail` evidence when the operation itself was correctly implemented; failure to enforce the cap remains a harness defect.
- The prior `CTRL-PERSISTENT-BASELINE` fail was preserved at `v26/z4/evidence/ctrl-persistent-baseline-pre-manual-order-fix-result.json` before rerun. Code inspection shows the same manual-ordering harness/probe defect can explain fuel winning the race, so the affected persistent/manual cells must be rerun in fresh scratch clusters after the fix.

No destructive formal rows have been intentionally executed yet.

## Non-destructive lifecycle checkpoint

Non-destructive lifecycle rows have now executed in fresh disposable copied PostgreSQL 18.4 scratch clusters. Results at this checkpoint: L1 pass, L2 pass, L3 pass, L4 fail, L5 pass, L7 pass, L8 fail, L9 fail; L2-POSITIVE-CONTROL pass. These are formal rows and `fail` is preserved as evidence rather than treated as a harness failure. L4/L8/L9 failures require evidence review before any interpretation; no destructive rows have been run yet.
