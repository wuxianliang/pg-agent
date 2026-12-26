# FULL1 preparation result — 2026-11-17

**BLOCKED: a new sealed revision is required. FULL1 execution has NOT started.**

PREPARE status: `NOT_RUN_BLOCKED_BEFORE_ADMISSION`; invocation count **0**;
attempt consumed **false**; exit code **not applicable**.
Confirmation status: `NOT_RUN_PREPARE_NOT_INVOKED` (no confirmation receipt).

## Exact failing static checks

1. `lanes/full1/PREPARE.py:43–49` reads `BASE/UPSTREAM-INPUTS.json`, checks its
   SHA-256 against the only CLI value, then requires
   `root_final_candidate_release is True` and `root_run_release is True`.
   Both existing values are **false**. The CLI authenticates the fixed file;
   it cannot redirect PREPARE to a new upstream artifact.
2. `PREPARE.py:102–103` requires reserve stage **prelaunch** and the exact
   path `BASE/RESERVE-ADMISSION.json`. The existing stage is
   **prelaunch_pending_independent_and_root**. A new receipt at another path
   cannot satisfy that path equality.

The existing candidate also has `root_final_candidate_release=false` and
`source_finalization_authorized=false`; the run contract has
`root_run_release=false` and `predecessor_independently_accepted=false`.
The predecessor placeholder is `accepted=false`. These are observations of
unchanged bytes, not an executed PREPARE failure. The prefix signing pattern
creates separate signed bytes; those bytes alone cannot replace this lane's
fixed inputs under the current prohibition on overwriting existing files.
No relocation, symlink substitution, monkeypatch, or validator change was used.

## Checks completed and limits

Dispatch, all seven dispatch basis pins, and dispatch markdown matched exact
sizes and SHA-256 values. The prefix acceptance is accepted for the prefix gate;
the independently pinned audit has `amended_verdict=PASS`, `blocking=[]`.
HEAD remains `324ca7396b7f72ce5de8555766162bed618a630f` and branch remains
`v25/m1-b1-closeout-2026-11-15`.
Reserve arithmetic matches `2478190592 = 168787968 + 2309402624`.
Upstream declares aggregate
`1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9`
and source_count 750; the 750 source rows were **not recomputed**.
Full package study, manifest/control/R4/free-space validation and runtime
preparation stopped at the binding blocker; no pass is claimed for them.
Existing prefix runs observed: only `run-01`; no retry/replacement was created.

## Deviations and missing deliverables

No new predecessor/candidate/run release binding, derived manifest, or PREPARE
admission was created because it could not be made consumable within authority.
PREPARE was not invoked, so stdout/stderr, `preflight-01/`, `ROOT-RELEASE.json`
and `FULL1-PREPARE-CONFIRMATION.json` were not created. Their absence is deliberate;
no successful or failed invocation evidence is fabricated. Only the BLOCKED
machine result and this human note were created, using O_EXCL at 0600.

No FULL1 execution, guardian, PG, provider, carrier or launchd was started.
FULL2 was not touched. No historical/signed evidence was modified; no source,
LITERAL-SPEC, PREPARE, validator or execution payload was changed. No Git write,
branch switch, main or B2 action occurred. A new sealed revision is required;
this result grants no execution or retry authority.

## Absolute paths and pins

| Artifact | Bytes | SHA-256 | Mode |
|---|---:|---|---|
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/FULL1-PREPARE-RESULT.json` | 9099 | `717b354ac99852ab49bbf321506a02b82a12f8d3a2aa8c7fd4cdc5061307fd9d` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-b1-root-r17h-full1-dispatch-order-2026-11-17.json` | 6484 | `267dd16ff2009709df33c8e0179b8900ddf7a35ac4f324c75cb0236d02c6d5ba` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-b1-root-r17h-prefix-acceptance-2026-11-17.json` | 12669 | `6ff76df6158b8d1a6cacc992c719679ed5044c460e76e33c6d7620205bab52ca` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-b1-root-r17h-prefix-acceptance-2026-11-17.md` | 5064 | `3ec1d259050506b1f08ff4e0819d8bb454145f0103b4fb9c3e3e49fabf3181f4` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/PREFIX-R17H-INDEPENDENT-AUDIT-ADDENDUM-02.json` | 56245 | `f6f176d96c293a8d114d28d11a358698c55be7b850b0e328248624511a5cdcdb` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-b1-root-r17-static-acceptance-2026-11-16.json` | 15083 | `50f005ed7868ce9fd485ed9df9027c7545177147219fc0372d07d0870770f771` | `0644` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-b1-root-r17-static-acceptance-2026-11-16.md` | 4489 | `71ff3f5df45f81b9dde990e8c59f911b24bf6796e9f7827b696ca5a464f5058c` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-b1-rss-4gib-amendment-2026-11-16.md` | 4714 | `1772a81e989a0a49b3e5822258107b0369810330199d2f31c20969617388477d` | `0644` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/LITERAL-SPEC.json` | 125431 | `2fa20a53c315f570b104fb0d303fa42f3856fac961bafaed0fa80cfdede072c1` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-b1-root-r17h-full1-dispatch-order-2026-11-17.md` | 3486 | `19801710c262a29ce800b5318cc9aa19e40e8d7d78c7a5777a56f9bb4c236834` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/PREPARE.py` | 19049 | `47ab94ba6798de938f4cfcae617f34c3598652cf4c6a666997ab22e9494e5e5b` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/UPSTREAM-INPUTS.json` | 3573 | `ce02ea659d862a406312f297bfc2f81b0b811910dcac15a2e6e7bfed40d546cc` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/ROOT-CANDIDATE-RELEASE.json` | 1995 | `8b93e6a635602296bc4454eefafba02684381abadd6e9587900aa1d281186d4b` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/PREDECESSOR-ACCEPTANCE.json` | 371 | `cb7f18c92228b773024d8ffbd3f299330ee7b1ab5297f24ed99d768df7344576` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/LANE-RELEASE-FIELD-CONTRACT.json` | 4094 | `c84ca7406f0caab362750bfff9c2cfbbb070e339f20d2f58f1eb8fd511b28daa` | `0600` |
| `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/full1/RESERVE-ADMISSION.json` | 4281 | `5aa8a601650d8231491ef1fc2aafc8da73353e8d74cde06fcb163f937de8bc21` | `0600` |

The human note’s own hash and size are reported in the dispatch response; it cannot self-pin.
