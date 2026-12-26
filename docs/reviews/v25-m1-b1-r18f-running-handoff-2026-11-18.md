# v25 M1/B1 r18f — detached FULL1 running handoff

Date: 2026-11-18. Historical status at initial handoff: **RUNNING; B1 UNVERIFIED; M1 INCOMPLETE**.

**Update observed at 22:31 +08:00: this run ended at approximately 22:06:45 with FAIL**, reason `a4_witness_control_reason:parameters-lf-True`, after 4,314 seconds and 278 started commands. Owner/guardian cleanup completed without error; the run is consumed and must not be restarted. See `docs/investigations/v25-m1-b1-r18f-full1-a4-witness-failure-2026-11-18.md`. The running observations below are preserved as launch-time history, not current status.

## Authorized work completed

The user authorized the device-rebinding follow-up. The original 752-file source remains byte-frozen: aggregate `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`; regression `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. No source changes, cache deletion, staging, commit or push.

Current worktree: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`; branch `v25/m1-b1-closeout-2026-11-15`; HEAD `324ca7396b7f72ce5de8555766162bed618a630f`.

- Qualification: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-device-refresh-01/qualification`.
- Lane `L`: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-full1-release-01/lanes/full1`.
- Investigation: `docs/investigations/v25-m1-b1-r18f-device-rebind-2026-11-18.md`.
- Independent review: `docs/reviews/v25-m1-b1-r18f-device-rebind-independent-review-2026-11-18.md`: static PASS, host prelaunch PASS, no blocker. Reviewer session `8276E002-C2FC-4884-8E97-7C69CC414AFB` completed before PREPARE.
- Root acceptance: `prompt-exports/v25-r18f-build-20261118-01/ROOT-PRELAUNCH-ACCEPTANCE.json`; fresh device 16777231, free 17,713,410,048 B, combined threshold 16,436,834,304 B.

r18e remains sealed, unprepared and preserved with its historical FAIL review. The consumed retry predecessor is still `r18d-full1-release-01/run-01`; neither prior lane may be restarted or altered.

## PREPARE and launch

Exactly one PREPARE executed from repository root with umask 077 and installed venv Python `-I -B`, with `--root-inputs-sha256 e6349b65ad9c7cd35bd851e91766c4ad07f5e0746f564475e3bd1743c371ba83`. Exit 0, `FROZEN_READY`, `preflight-01` only; source_count 752 and current_device 16777231.

- `preflight-01/FROZEN.json`: `5d2cfb244b7be859016afe8fb5fe1f312923434a8852f031288caa9e9b278695`.
- `ROOT-RELEASE.json`: `125b8c68d38bad37d9ffe69f3c9a630799ffa68c099a1885cd44d5ff99e47768` (2,900 B).

The coordinator independently rehashed the actual release and its root candidate, lane release, fresh freeze and coordination-log pins, and rechecked fresh scope/device/free space immediately before launch.

The one-shot private launcher `prompt-exports/v25-r18f-build-20261118-01/LAUNCH-DETACHED.py` executed with that ROOT-RELEASE SHA. Its `Popen` uses the exact spec environment, new session, DEVNULL stdin and O_EXCL/0600 launch.log, and returns without waiting. Invocation returned exit 0 immediately. Private `DETACHED-LAUNCH-INTENT.json` and `DETACHED-LAUNCH-RECEIPT.json` retain launch details.

- Owner PID 58119; actual PPID 1, PGID 58119, SID 58119 at first observation.
- Guardian PID 58121, PPID 58119, PGID 58121; birth `[1795006491,646510]`.
- Launch receipt `launched_ns=1795006491351592000`.
- First observation after approximately 23 seconds: 35 heartbeats, newest `000034.json` age 0.1 seconds, free bytes 17,393,123,328, owned RSS 1,257,259,008.
- `launch.log` reported `stage=full_running`.
- At that observation, no guardian `outer-result.json` / `launcher-failure.json`, no owner `launcher-failure.json` / `completion.json` existed. This is a running-state observation, not a PASS.

## Continue this task

1. Read current `L/run-01/guardian/heartbeats/`, `L/run-01/guardian/outer-result.json`, guardian and owner `launcher-failure.json`, owner `command-result.json` / `completion.json`, and `L/launch.log`. Use the actual PID birth identity and evidence; PID number alone may be reused. Do not rerun PREPARE or launch.
2. FULL1 may take up to four hours. Read-only polling must not own or wait on its process lifetime. Preserve all evidence and do not signal a healthy owner.
3. After termination, apply the pinned B1 validator/independent acceptance recipes from `L/INDEPENDENT-ACCEPTANCE-INPUTS.json`, then obtain independent result review. Root-owned completion by itself is `FORMAL_CANDIDATE_EVIDENCE_NOT_ACCEPTANCE`.
4. Do not equate FULL1 PASS with full B1/M1 completion: retain every governing acceptance obligation, including any separately gated FULL2 requirement. Only when the entire milestone is actually accepted should required closeout artifacts be updated and the authorized path-by-path commit/push sequence considered. Never `git add -A`, force push, modify frozen regression/source, or retry this consumed run in place.
5. If a new source defect appears, report the evidence and repair plan before modifying source. An abort or failed run remains failed; do not lower its checks or overwrite its artifacts.
