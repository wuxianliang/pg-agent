# B1 W2C cleanup finite receipt

2026-11-13. **W2C implementation and finite controls complete only; B1 UNVERIFIED / M1 INCOMPLETE.** Source/test writes stopped after the candidate below. No production prefix, FULL, PG, provider, build, Oracle, archive or Git write was performed. The full-entry script below is finite bootstrap/transport infrastructure, not a FULL candidate.

## Binding and exact scope

Initial/final durable binding is `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`; physical root `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`, branch `v25/m0-baseline`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. Final index empty; the four pre-existing tracked modifications remain. Existing dirty/untracked work retained. W1 hold was observed until root's explicit release.

Changed: `v25/harness/m1_b1_process.py`, cleanup-related hunks in `v25/harness/m1_b1_outer.py`, new `v25/tests/test_b1_joint_repair_controls.py` (`--mode seams`), and this receipt. Existing nested/owner-fault/full-entry test sources were used unchanged. No edits to sibling regression/memory work, suite/contracts, W1 files, root r2 plan, frozen689/evaluators/baselines/counts/budgets.

## Final implementation

- Direct Guardian worker and inner command cleanup receive the captured owner/admission birth identity. Missing/unknown/reused identities suppress that target's TERM/KILL. Leaderless members require previous owned birth/uid/PGID proofs. Guardian observes all targets before calculating the existing gone predicate.
- Cleanup-specific `PROC_PIDTBSDINFO` uses **arg1**; complete matching zombies are `REAP_PENDING` only. Shared admission `process_identity` is unchanged. Direct children get an actual bounded `wait`/reap check before final group probing, including the poll-None/member-ESRCH transition.
- Cleanup uses `PROC_PGRP_ONLY` with a non-NULL fixed **4096-PID / 16384-byte** buffer. Errno is precleared and immediately captured. Error-zero, negative/unaligned/full/overflow counts, duplicate/nonpositive PIDs and identity mismatches fail closed. Successful EMPTY enumeration is only a gate to the original native `killpg(pgid, 0)`; it never certifies GONE.
- Initial/escalation checks refresh native live+zombie membership, so cached LIVE cannot bypass a subsequent zombie transition. Observation and pipe drain use the existing absolute TERM/KILL/final deadlines; live members retain KILL escalation. No timing sleep was introduced as a fix. Once native ESRCH establishes GONE, that target never signals the old PGID again.
- Historical errors never clear; actual group-probe EPERM always fails even after later ESRCH. Existing strict terminal/ledger fields and `CommandCleanup.finish` seam remain. Bottom cleanup performs no evidence writes. Each caller writes one error-only sidecar after cleanup; write failure preserves earlier causes and forces failed cleanup. Successful-route observation files are explicit test-seam artifacts only. Strict bounded ps parsing is cleanup-only; original sample/tick RSS accounting is retained.

Root's authoritative XNU adjudication used public tag **12377.121.6**, while this host actually reports **xnu-12377.161.14~5** (Darwin 25.6.0). Relevant root-supplied source references: `bsd/kern/proc_info.c:2198–2212` (arg0 excludes zombies), `bsd/kern/kern_exit.c:2967–2991,3165–3168` (group leave before zombie removal; wait terminal return after reap). NOTE_REAP and process enumeration are not group-disappearance proofs. This worker qualifies the concrete native API branch below; it does not claim an exact installed-kernel root cause from the public source.

## Actual commands and exits

All commands ran from the bound root with the existing environment; dependencies were not changed.

```sh
uv run --no-sync python v25/tests/test_b1_joint_repair_controls.py --mode seams --evidence-dir prompt-exports/v25-w2c-joint-finite-20261113-01
uv run --no-sync python v25/tests/test_b1_joint_repair_controls.py --mode seams --evidence-dir prompt-exports/v25-w2c-joint-finite-20261113-02
uv run --no-sync python v25/tests/test_b1_joint_repair_controls.py --mode seams --evidence-dir prompt-exports/v25-w2c-joint-finite-20261113-03
```

- **01 exit1**, `b1_joint_real_leader-exit`: PGID39977/member39979 had matching ownership proof; TERM sent; seq7 `SIGTERM.grace/killpg.0` returned EPERM1, seq9 ESRCH. Final GONE with historical errors remained failed. No post-signal member status was captured, so zombie mechanism was not proved.
- **02 exit1**, `b1_joint_real_TERM`: PID=PGID54341 was complete136/status2 before TERM. Seq6 recorded not yet reaped; seq7 arg0 member query returned zero/ESRCH; seq8 group probe returned EPERM **24.75µs** later; seq11 ESRCH about **0.712ms** later. The intervening poll result was not recorded, so exact reap-at-seq8 was unknown. This established that member ESRCH alone did not settle the group. Both failures were stopped, preserved and diagnosed before source corrections; **01/02 remain immutable FAIL**, never combined with 03.
- **03 exit0** on the new final candidate: **40 seam controls**, actual arg1 zombie/API qualification, real normal/TERM/KILL/leader-exit groups, and caller sidecar-write/resource failure controls. Error-zero/empty distinction, truncation, unknown/reuse, prolonged live escalation, zombie timeout, wait timeout/error, transition during pre-KILL wait, no signal after GONE, final-probe EPERM and historical failure retention all exercised.

```sh
uv run --no-sync python v25/tests/test_b1_owner_fault_controls.py --evidence-dir prompt-exports/v25-w2c-owner-fault-20261113-03
uv run --no-sync python - <<'PY'
import subprocess,sys
cases=('nested-clean-resource','nested-EPERM','terminal-missing','terminal-malformed','terminal-truncated','terminal-wrong-candidate','terminal-wrong-token','terminal-wrong-PID','terminal-wrong-source','terminal-bad-cleanup-type','final-receipt-boundary')
for case in cases:
    argv=[sys.executable,'-B','v25/tests/test_b1_nested_owner_controls.py','--case',case,'--evidence-dir','prompt-exports/v25-w2c-nested-20261113-03/'+case]
    result=subprocess.run(argv)
    print(case,'exit',result.returncode,flush=True)
    if result.returncode: raise SystemExit(result.returncode)
PY
uv run --no-sync python v25/tests/test_b1_full_entry.py --evidence-dir prompt-exports/v25-w2c-full-entry-finite-20261113-03 --python-closure /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-recovery-full-entry-20261112-01/PROPOSED-PYTHON-CLOSURE.json --python-closure-size 25793 --python-closure-sha256 18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da
```

All **exit0**; nested wrapper and each of its **11 children exit0**. Owner faults cover inner spawn evidence, outer registration collision and actual parent exit. Every nested case has actual worker exit−9 and outer GONE/reaped/errors[]; expected classification is 2 for clean resource/final receipt boundary, 1 for injected EPERM and eight malformed/misbound/missing terminal cases. The original resource cause is retained. Full-entry's original 23 cases and F24–F26 pass; F26 worker/classified exits are 2/2, fixture null, native cleanup GONE/reaped/errors[], no signals. Its reason is the deliberate bootstrap closure-pin rejection, not a production prior-stop qualification. It had already started when root permitted deferral, so it was completed.

Read-only `python3` syntax/AST/source-pin comparisons and initial/final physical Git/status checks also **exit0**. No unchanged failed batch was rerun; each 01→02→03 run used changed source and separate evidence.

## Concrete positive native evidence and terminals

`prompt-exports/v25-w2c-joint-finite-20261113-03/real-native-zombie/observer-result.json`: owned group68857, child68859 (same group, no detached session). Arg1 returned complete136/status2 then **complete136/status5**, same uid501/birth `[1794541352,130735]`, errno0. Native enumeration contained `[68857,68859]` (8 bytes/errno0); actual wait returned0, enumeration then contained only `[68857]` (4 bytes/errno0), and child identity returned ESRCH. Child was reaped in finally. The enclosing owned command subsequently finished native GONE/reaped/errors[].

`prompt-exports/v25-w2c-joint-finite-20261113-03/leader-exit/control-cleanup-observations.json`: PGID68875/member68877, stored birth proof survived PPID change to1. TERM sent at seq21; post-signal member observations retained. **Seq41 actual direct wait/reaped → seq42 non-NULL native EMPTY/0 bytes/errno0 → seq43 native killpg0 ESRCH3**. Final `group_gone=true`, `leader_reaped=true`, `cleanup_errors=[]`. These are positive route facts from an explicit test observer, not a claim about the mechanism of failed01/02.

Real normal exit0/no signals; TERM exit−15/TERM only; KILL exit−9/TERM then KILL; leader-exit leader exit0/TERM only: all native GONE/reaped/errors[]. The sidecar failure negative control makes one publication attempt, retains `b1_resource_output` plus prior cleanup error, and classifies exit1 despite actual group GONE. Successful production cleanup emits no cleanup sidecar.

Private summary pins (SHA256):

| Artifact under `prompt-exports/` | SHA256 |
|---|---|
| `v25-w2c-joint-finite-20261113-03/result.json` | `3ae1015ef93c7fbc3f691ddc85bdc349e0079486df6ab7b84a3edab39701262f` |
| `v25-w2c-joint-finite-20261113-03/real-native-zombie/observer-result.json` | `e9691aa344e7f6deec2cefc368df0cec7632428a0caf8bf789096218e5078ee0` |
| `v25-w2c-joint-finite-20261113-03/leader-exit/control-cleanup-observations.json` | `4ab47616cd69b4ba0cd39d53b3f787938f420dedc11bfce0a36d2921b9118d83` |
| `v25-w2c-owner-fault-20261113-03/result.json` | `d9c34398ba912f729e5bb9c9ae7ba71f4f1287bf87532a4cdd2910789eaf9f1d` |
| `v25-w2c-full-entry-finite-20261113-03/result.json` | `4e984ec286bd4cd38a27dad3919884a87e207cefbc753c4758fc6536b4bc3ef0` |

## Final source pins and unchanged proof

These exact bytes were captured by 03 and independently re-read unchanged after all regressions:

| Path | Bytes | SHA256 |
|---|---:|---|
| `v25/harness/m1_b1_process.py` | 38801 | `652c9d068ea15d0442f54af5f66ff2ca531ef10ccbd1094c642e4bc7bc0a3fc4` |
| `v25/harness/m1_b1_outer.py` | 59308 | `a6f7eb71a0686c8e10c58c0d29d2fe679baaedf851e63c522f61cb2c356f183e` |
| `v25/tests/test_b1_joint_repair_controls.py` | 38498 | `a04ab8144b47c1de0556880b45cbd73b6e2071afa269cc8e41cfe23543219173` |
| `v25/harness/m1_b1_terminal.py` (unchanged) | 1757 | `5a4d2eacb97672145bca7f6d7c1a641450a7ea06296e83114727941b06823ced` |
| `v25/harness/m1_b1_ledger.py` (unchanged) | 10810 | `8d8efc01ab15d31d4d660592da42879d5436df73eb636841fe09f210f3a5d521` |

Exact function-source comparison against W3's captured `prompt-exports/v25-w3-full-entry-finite-20261113-02/F26-diagnostic-admission-intent/guardian-source.py` passed: `worker_entry_argv` SHA `afe03646e25546d1838be09936b194c4b8a0dd009d606cc71982ecd868864b58`; `main` (parser/reason forwarding) `0ad65cdf07759a17f526e3fb3c6fa888e2950414a89beb575c047f11098191a4`; shared `process_identity` `4e8f4c1ce3de934a0e0b2e98ae895ba107c379325ef2b0c98048836214a474ed`. Exact `group_state` source comparison against preserved 01 passed (`61be7f224ddb9121362330f485eeee58b28f837a36b4af584906f10017c8f814`), as did identical `LIMITS` AST (`71ed622a2adfd4ef9846acf5e6b5a8f2a757ca83782a0bf2fca3e200fa167484`).

Remaining: root's combined W1/W2/W3 rechecks, final closure/aggregate freeze and R4 rebind, actual production-prefix resource/cleanup audit, then any authorized FULL qualification. These finite processes do not prove every real runtime ownership/timing window, 2GiB prior RSS, OS root cause or B1/M1 acceptance. Any future actual EPERM remains a failed candidate. **No more source/test writes or tests from this task.** SQL_LOAD_ORDER: N/A.
