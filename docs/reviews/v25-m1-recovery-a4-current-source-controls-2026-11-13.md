# V25 M1 A4 current source controls — first attempt STOP (2026-11-13)

Status: `STOP_FIRST_ATTEMPT_TIMEOUT_15S`.

One actual business child was launched against the current worktree and the
unchanged `m1_a4_contracts.source_controls(store, copy_source=...)` entry.  The
fixed 15 s child wall expired while the child was still inside
`evidence_namespace_controls`; the finite owner sent `SIGTERM`, reaped the
leader, and observed the process group gone.  `source_controls` did **not**
return, so no `source-controls.json` or `payload-result.json` exists.  No retry
was made, no source was changed, and no child wall was widened.

This is a preserved first failure, not a source-controls pass.  B1 remains
`UNVERIFIED`; M1 remains `INCOMPLETE`; PG remains `NONE`.

## Binding

- Worktree: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
- Branch / HEAD: `v25/m0-baseline` / `324ca7396b7f72ce5de8555766162bed618a630f`
- Actual source identity (`v25-b1-source-identity`): **744 files**, aggregate
  `9803e7bf359ca1e09b9481788e6703a67c5490248b17d5e18fe4bf49304798a3`.
  The payload's before capture and the owner's preflight are byte-identical
  (`source-identity-before.json` / `source-preflight.json`, 95,026 bytes,
  SHA-256 `efe7b1711813911218f5c89a4ca2a1c0db490cecff8d3203f6446fa213cfb6a7`).
- Post-failure recheck (`POST-FAILURE-STABILITY.json`, 5,874 bytes, SHA-256
  `776a8c98583325edff120cd83df26485caca5607420f972aa5cfe63c392153f0`):
  source count/aggregate still 744 / `9803e7bf...`; source equality `true`;
  heldlog, `/bin/ps`, `m1_b1_process.py`, `m1_b1_outer.py`, and
  `m1_a4_contracts.py` all equal before/after.
- The old 743 / `004f946b...` identity is invalid and was not used.

## Frozen launch

- Payload: `SOURCE-CONTROLS-PAYLOAD.py`, 4,852 bytes, SHA-256
  `5c4aec7b31d2168eb638b434e304d167006911381c134e16e3e669cc6a946799`.
- Owner: `RUN-SOURCE-CONTROLS.py`, 13,149 bytes, SHA-256
  `7c897f1cb4a3b7346b0ed832248fc91564f9b8b89024030adc4e615cb74ff5c5`.
- Site closure: `PROPOSED-PYTHON-CLOSURE.json`, 25,793 bytes, SHA-256
  `18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da`
  (135 files).
- Interpreter: approved link `/Users/wxl/Projects/pg-agent/.venv/bin/python`,
  target/resolved
  `/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12`.
- FULL pre-site stage: `-I -S -B`; site re-exec: `-I -B`.  The child's observed
  pre-site flags were `isolated=1,no_site=1,dont_write_bytecode=1`; the
  validated site-stage flags were `isolated=1,no_site=0,dont_write_bytecode=1`.
- Guard: `/usr/bin/sandbox-exec -p '(version 1)\n(allow default)\n(deny network*)'`
  profile SHA-256 `9c5b74ccb7b1548dff667033de6f0b70fd71aa836247c164b64ba8bfdaeb4a3b`.
- Child environment is the full-entry allowlist: `PATH=/Users/wxl/.local/bin:/usr/bin:/bin`,
  `LANG=C`, `LC_ALL=C`, `HOME=<private>/home`, XDG dirs under that home,
  `TMPDIR=/tmp`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONHASHSEED=0`,
  `UV_OFFLINE=1`, `UV_NO_SYNC=1`, `UV_NO_ENV_FILE=1`,
  `__CF_USER_TEXT_ENCODING=0x1F5:0x19:0x34`.
- The payload used only `B1Build.__new__(B1Build)`, set `source` and `recipe`,
  called the reviewed `builder.a4_copy_source(source)`, then called exactly:
  `source_controls(store, copy_source=copy_source)`.
  It did not construct `B1Build`/`B1Inputs.capture`, did not call `run_a4` or
  PG, and did not test other phases.
- Complete argv/environment and composed entry are frozen in:
  - `execution-01/command.json` (40,590 bytes, SHA-256
    `44b7b48f640f6b955dac33ab3b4079305cb85ae00623ff22b0fb9a18ab0c30f7`)
  - `execution-01/composed-code.py` (17,582 bytes, SHA-256
    `19e43e4a16b5f3c137c5d1ec6af6c49994d0d783246e9db40a81dbf7a5efe8f8`)
  - `execution-01/pins.json` (1,507 bytes, SHA-256
    `c05d5b6132001db57d7ca5a6e7b595c601ccfda18a2f44c753ce10337ad8995e`)

## One actual call and the failure

- Owner PID: `8342`.
- Business child PID/PGID: `8347` / `8347`; observed identity and planned
  identity agree.  The owner is outside the guard; the child is under the
  deny-network OS guard.
- Child terminal (`execution-01/terminal.json`, 5,577 bytes, SHA-256
  `4c2e6218793fcba6312924e0a4406075655f582af80191c0ee965e374e33c458`):
  `exit=-15`, `timeout=true`, `cancelled=false`, `elapsed_ns=15101639833`
  (15.101639833 s), `resource_reason=null`, `monitor_failure=null`,
  `terminal_evidence_errors=[]`.
- Cleanup: `leader_reaped=true`, `term_requested=true`, `leader_killed=false`,
  `group_gone=true`, `group_observation=GONE`,
  `found_after_leader_reap=false`, `cleanup_errors=[]`.  The signal event is
  exactly one `cleanup.killpg` `SIGTERM` to PGID 8347.
- Child streams: stdout 73,574 bytes, SHA-256
  `3c0831a5ef492b123dda6f11ec3b7748555bb524c98f5cc10bc56c40f5637a50`;
  stderr 0 bytes, SHA-256
  `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.
- Resource samples: maximum sampled group RSS 269,090,816 bytes; minimum free
  17,706,602,496 bytes; maximum scratch 5,533,696 bytes; maximum tree entries
  1,562; output 73,574 bytes.  No memory, disk, output, or tree threshold was
  hit; the sole stop cause is the fixed 15 s wall.  RSS is a sampled threshold,
  not a hard allocation limit.
- The child completed the bootstrap and entered `source_controls`.  The last
  completed top-level control artifact is `sql-witness-controls.json`.  It then
  entered `evidence_namespace_controls`; that directory contains 14 sub-check
  directories (`actual-event`, `actual-finish`, `actual-validator`, `deep-0`,
  `deep-1`, `exclusive`, `first-secret`, `late-interrupt`,
  `native-profile-mutant`, `preopen-file-budget`, `same-suite-filename`,
  `second-secret`, `shallow`, `wrong-name`) but no final
  `evidence-namespace-controls.json`.
- Absent because the function did not return:
  `evidence-namespace-controls.json`, `sql-call-projection-controls.json`,
  `install-source-controls.json`, `source-controls.json`, and
  `payload-result.json`.  Therefore the final `source_controls` fields
  (`status`, `copy_order_controls` count, `pg_executed`,
  `rust_tests_executed`, `a4_acceptance`, `m1_complete`, etc.) are unavailable
  and are not invented here.

## Exact partial outputs that did complete

All completed files have `pg_executed=false`; where present,
`rust_executed=false` and `a4_acceptance=false`.

| Control | File | Exact result |
|---|---|---|
| `claim_boundary_controls` | `claim-boundary-controls.json` | 12 checks; `status=PASS_COMPARATOR_ONLY` |
| `copy_order_controls` | `copy-order-controls.json` | 7 checks; `status=PASS_REAL_COPY_CONTROLS_ONLY`; real workspace 18 rows |
| `repair_controls` | `repair-controls.json` | 27 checks; `status=PASS_SMALL_REPAIR_CONTROLS_ONLY` |
| `int_limit_controls` | `int-limit-controls.json` | `status=PASS_NO_PG_LIMIT_PROJECTION_WITNESS`; `mutant_count=171`, `mutants_rejected=171`, `positive_count=96`, `wide_parse_count=32` |
| `bootstrap_retention_controls` | `bootstrap-retention-control/result.json` | 18 checks; `status=PASS_NO_PG_INHERITED_FAILURE_CONTROLS`; `helper_started=false`, `no_setup_db=true`, `scope_enter_calls=1`, `retained=true` |
| `held_commit_controls` | `held-commit-controls.json` | 397 checks; `status=PASS_NO_PG_HELD_COMMIT_CONTROLS` |
| `sql_witness_controls` | `sql-witness-controls.json` | 15 checks; `status=PASS_NO_PG_SQL_WITNESS` |
| `evidence_namespace_controls` | (no final JSON) | reached `actual-finish`; incomplete |

The original seven copy checks are present exactly as follows in
`copy-order-controls.json` (3,087 bytes, SHA-256
`b8cf38e1650f64b9bc40c0eaf3a0cc3f15cd70b6a0e5c31ca8ad3e278905ce19`; the same
hash as the accepted copy-adapter qualification):

1. `real-workspace-db-file-and-directory` — 18 copied rows, no error.
2. `missing` — `a1_copy_destination_identity_mismatch`.
3. `extra` — `a1_copy_destination_identity_mismatch`.
4. `duplicate` — `a1_copy_destination_identity_mismatch`.
5. `bytes` — `a1_copy_destination_identity_mismatch`.
6. `symlink` — `a1_cache_tree_symlink`.
7. `inherited-pending-lock-filter` — `rows_without_lock=17` (the control's
   original baseline is 18 rows and it restores that baseline).

The reviewed adapter therefore passed seven copy-order checks before the later
timeout; this is not a final `source_controls` pass.

## Retained original runtime

`bootstrap_retention_controls` intentionally exercises the inherited failure
path with `server_helper_scope` patched to fail.  `run_pg` is called, but the
patched helper raises before `setup_db`/`Popen`/PG; `helper_started=false`.
The failed runtime is deliberately retained, not deleted or normalized:

- `/private/tmp/v25-m0-pg-032ua9xq`
- mode `0700` (`448` decimal), uid 501, inode 219189025
- `state=FAILED`, `retained=true`, `exists=true`, `cleanup_failed=true`
- ownership records `owner_pid=8347`, `owner_parent_pid=8342`,
  `owner_pgid=8347`; instance `ea0689b564534fbd822a7c8334ec40fd`
- `normal_cleanup` simulation path `/private/tmp/v25-m0-pg-m056tk31` is
  recorded absent.

This path is outside the private evidence directory and must be preserved for
the owner/root inspection.  No cleanup was attempted after the timeout.

## Scope / no-PG checks

- No PG connection was acquired by the completed controls; no Rust/Cargo,
  provider, build, evaluator, or phase-seal action occurred.
- `repair_controls` ran its original 27 bounded synthetic Python children via
  `DuplexDriver` and `guarded_command`; these are synthetic control children,
  not business processes.  No network is allowed by the guard.
- `bootstrap_retention_controls` did call `run_pg` as part of the original
  control, but the patched `server_helper_scope` failed before
  `setup_db`/Popen/PG, as the receipt shows.  This is the original
  fail-before-PG path and is intentionally retained.
- No FULL stage, `run_a4`, `B1Inputs.capture`, PG setup, B1 acceptance, or M1
  completion was run.

## Evidence seal

- Failure delivery manifest:
  `prompt-exports/v25-m1-recovery-a4-current-source-controls-20261113-01/FAILURE-DELIVERY-MANIFEST.json`
  — 501,688 bytes, SHA-256
  `a01276470d17870b9b38bb36c7404c890fd0e4ccc1cd6f55a3ea59f7d19e359b`.
- Manifest format `v25-current-a4-source-controls-failure-delivery-v1`;
  1,592 entries; the manifest itself is excluded; root stat is captured after
  the `O_EXCL` reservation.  Independent read-only verification found zero
  entry/hash/stat drift and a matching root record.
- `xattrs=NOT_CAPTURED`; no xattr claim is made.  Intentional symlink types and
  targets are recorded as symlinks, not followed.
- Key paths:
  - `execution-01/FAILURE-SUMMARY.json` (10,135 bytes, SHA-256
    `14ff7a419444e06c13faac59630c94edd0595717574bbac160f11b65781ebbd3`)
  - `execution-01/terminal.json`, `execution-01/stdout`,
    `execution-01/stderr`
  - `execution-01/composed-code.py`, `execution-01/command.json`,
    `execution-01/pins.json`
  - `runtime-01/evidence/source-identity-before.json`
  - `runtime-01/evidence/copy-order-controls.json`
  - `runtime-01/evidence/bootstrap-retention-control/result.json`
    (2,315 bytes, SHA-256
    `ef5aee12608196fc7f3278921e5d96d93606d337d2b7caf2b0bdf48e226b03fe`)
  - `runtime-01/evidence/POST-FAILURE-STABILITY.json`
- Private allocation: 6,574,080 bytes, well below the 128 MiB private bound.

## Preparation notes (not business attempts)

1. The first wrapper invocation used `./RUN-SOURCE-CONTROLS.sh` and was denied
   because the private script is mode `0600`, not executable.  Nothing was
   launched.  The retry used `/bin/sh RUN-SOURCE-CONTROLS.sh`, which is the
   intended no-exec-bit invocation.
2. The first owner invocation then failed with `ModuleNotFoundError: No module
   named 'v25'` before creating `home`, `runtime-01`, or `execution-01`.  The
   owner script was missing its explicit `sys.path.insert(0, ROOT)`; that
   launcher-only bug was fixed.  No business child existed in either
   preparation failure.
3. The third invocation started the one actual business child.  It timed out at
   the fixed 15 s wall and was stopped; there was no business retry.
4. An accidental broad read-only grep for the closure hash under
   `prompt-exports/` ran too long and was killed (`bash-171bc7a2c869482a`,
   killed).  It produced no business evidence and is recorded only as a
   preparation diagnostic.

## Root decision requested

The unchanged `source_controls` is not cheap enough for the fixed 15 s child
wall on this host: `evidence_namespace_controls` performs two 10,000-level
deep-canonicalization runs and then the actual-finish checks, and the child was
still progressing when the owner stopped it.  I did not raise the 15 s limit,
did not rerun, and did not change product source.

Please decide whether to authorize a larger, explicitly reasoned child wall for
a fresh attempt, or to narrow/replace the control scope.  No such widening is
performed or implied by this report.  B1 remains `UNVERIFIED`, M1 remains
`INCOMPLETE`, and PG remains `NONE`.
