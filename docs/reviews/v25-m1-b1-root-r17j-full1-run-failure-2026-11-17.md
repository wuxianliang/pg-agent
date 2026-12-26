# r17j full1 run failure — B1 not accepted — 2026-11-17

- status: `BLOCKED_RUN_FAILURE_NO_RETRY`
- accepted: false
- one PREPARE + one full1 launch; validator exit `1`; elapsed `4216.78` s
- all `278/278` **terminal evidence checks valid** (`nested_terminal.failed=false`):
  - `271` exit `0`
  - `7` expected negative controls: `2x101` transport-feature compile errors
    (`a1_transport_features_mutually_exclusive`, `a1_transport_feature_required`),
    `2x2` skeleton-incomplete (`a1_skeleton_incomplete`), `3x1`
    `a3_holder_bytes_changed` holder-tamper detection
  - `unexpected_nonzero: []`
- **first unexpected failure:** `guardian.tick` `ContractError`
  `b1_guardian_process_identity`; guardian exit `-15` / classified `1`; guardian
  launcher-failure `b1_guardian_batch_failed`
- validator: `postflight.original_outer_terminal` `AssertionError` at
  `ROOT-OWNED-VALIDATION.py:187`; `PG_owner`
  `NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`
- cleanup: registered group gone; direct worker term requested; no PG process;
  `fixture_runtime: null`
- free at end: `14223130624` B; free − R = `11744940032` B; run minimum `8,589,934,592` B
  still met; no numeric gate lowered
- one attempt consumed; no retry, sourcefix, or hot-patch
- **B1 not accepted; M1 remains INCOMPLETE; FULL2 remains LOCKED; no Git write**

## Evidence

- `prompt-exports/v25-r17j-build-20261117-01/RUN-FAILURE-R17J-2026-11-17.json`
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17j-full1-release-01/lanes/full1/run-01/owner/command-result.json` — exit 1, first_failure null
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17j-full1-release-01/lanes/full1/run-01/owner/launcher-failure.json` — AssertionError,
  `postflight.original_outer_terminal`, `PG_owner NOT_RETURNED...`
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17j-full1-release-01/lanes/full1/run-01/guardian/outer-result.json` — error
  `guardian.tick/b1_guardian_process_identity`, exit -15, nested 278 results
  (271/7)
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17j-full1-release-01/lanes/full1/run-01/guardian/abort-before-cleanup.json` — 282 registered
  groups; observed groups match; guardian reaped
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17j-full1-release-01/lanes/full1/run-01/owner/8378069763666-167dac98e4b1-result.json` and the
  other six negative-control result files
- `prompt-exports/v25-r17j-build-20261117-01/LAUNCH-R17J.exit` — 1

## Next step

Root review of the guardian process-identity failure; a **new revision/plan** is
required before any further full1 attempt. No retry is authorized.
