# v25 R2 typed permission repair — 2026-11-12

**62 focused controls PASS; R2 NOT RELEASED.** One newly frozen entry03 batch returned0 with stderr0. Coordinator independent audit is UNRUN; implementation did not selfcheck it. B1 UNVERIFIED, M1 INCOMPLETE, external device UNBOUND, PG owner NONE. No R3, original8controls, B1Inputs.capture, Cargo, PG, provider/network, archive operations or Git writes.

## Named correction and freeze

Only formal change relative to sealed entry02: `_r2_private_modes()` locally imports existing common.ContractError and explicitly raises it for the same three predicates/reasons. Global check(), case(), original59 and all R1 functions remain byte-identical. Root independently accepted the tiny exact diff at final test50966/SHA256 `523007e6c70227e9f652e8b4e85ccee57c7eaecc5cce3e42cc5558c965453d15`. Contracts13182/SHA `0aa8b52cd39a4c480a9265a4c876b213f29cd8da4817afe5bae1620e4a9c0f82` and phase_facts50188/SHA `ef53dee3f06de4082c10e11b16cd13eea00709989f8addd0fd7bd3752e3b14da` are unchanged. This is a named new candidate, not an automatic retry of entry02. No source edit followed execution.

Private root `prompt-exports/v25-m1-recovery-r2-20261112-03`. FROZEN.json SHA256 `0aad0085717f4bbc7dc0e5a4256dff0b31cfe771007039b63a21f30ccec878de`; source740 before=AFTER aggregate `97ae01e121d12c30b092d313b05d215dade8ac99705f15206a5e8468c8c13470`. All892 full readset and1597 typed predecessor records, metadata/xattrs and exact sets remained equal. Entry01/02 and reports are immutable. Old entry01 still has its exact62 directories0755; no chmod, recreation or old launcher invocation occurred. Its inherited umask remains NOT_CAPTURED.

## Actual controls and private modes

RESULT.json is9328 bytes/SHA256 `6bb42ac99acc6bb562774070f1b6c5bc4a5759f8950eb34510800b7c848406a3`. Its62 durable rows match EXPECTED-59.json plus EXPECTED-PERMISSIONS.json in exact order, IDs and expected/actual reasons. The original59 cover the approved125/7997 context, historical0→125 transition, equal/partial/rollback cases, malformed snapshots, original real-tree verifier and full synthetic command-artifact disagreements. Original verifier/old consumers/guard/owner/typed_equal remain unchanged; no seal is minted.

| Added permission control | Actual result |
|---|---|
| permissions-creation-umask-0077 | PASS, reason null |
| permissions-recursive-private-tree | PASS, reason null |
| permissions-preexisting-failed-tree | PASS, exact ContractError reason r2_private_directory_mode |

The new child explicitly set/measured0022 before run_r2, which establishes0077 before any fixture creation. This measured new setup does not backfill the old unknown umask. The negative reads immutable entry01; no insecure new fixture or permission exemption exists. The fixture qualifier counted143 directories0700 and125 files0600 before publishing RESULT; RESULT adds one0600 file. Publication qualifies the partial and links the same inode before removing the partial; final qualification completed, RESULT.partial is absent. Full new-tree modes including sealing files are captured in the manifest without exceptions. Proven META-v3 ctypes collector retains original1MiB/16MiB xattr bounds; no unavailable os.listxattr API is used.

## Actual command, cleanup and resource facts

Execution cwd is `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`, bound v25/m0-baseline/HEAD324ca7396b7f72ce5de8555766162bed618a630f. Actual command: `/bin/sh prompt-exports/v25-m1-recovery-r2-20261112-03/RUN-READY.sh 0aad0085717f4bbc7dc0e5a4256dff0b31cfe771007039b63a21f30ccec878de`; tool chunk a2405f exit0. Frozen full argv and actual original-guard argv, cwd and exact15-key environment are retained in FROZEN.json, driver-01/COMMAND.json and original owner intent. Approved Python uses `-I -S -B` with explicit-root/hash bootstrap. The explicit fifteenth environment key is frozen R2_DEADLINE_NS; CF value is UID501-bound. Original host finite owner runs outside original OS guard; actual child runs inside it. Python hook denies spawn/network and out-of-new-private writes, checking both link endpoints and unlink publication.

Driver PID/PGID27462, birth[1794473237,110532]. Child PID/PGID27523, parent27462, birth[1794473238,753873]. Actual child exit0; stderr0/SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`. Owner elapsed6113436083ns; control inner elapsed5.737710084002174s. Original terminal: leader_reaped=true, group_gone=true, group_observation=GONE, cleanup_errors=[], terminal_evidence_errors=[], no timeout/cancel/resource/monitor failure. Driver cleanup was not independently monitored and is not claimed as another owner terminal.

Original15s group/240s driver/1800s total, private128MiB/output32MiB/RSS2GiB/free>=8GiB limits remain. Sampled group RSS peak302219264 bytes, minimum free11478597632 bytes, maximum sampled batch allocation1945600 bytes. These are focused-window facts, not B1/full resource acceptance. EVIDENCE-SUMMARY.json SHA256 `8e1655b757d390eb36a1dae8829a79c8f848cdf319acc3acbe3256c40d5e40bb`; full AFTER.json preserves source/readset/predecessor comparisons.

## Coordinator audit — UNRUN

AUDIT-LAUNCH.py uses original host finite owner outside guard; original guard wraps the read-only audit child. Child denies writes/spawn/network before project imports. Hash-pinned checks read persisted62 rows, actual argv/env/identity/raw/terminal/cleanup, original approved archives, all current readset metadata/xattrs, all1597 predecessors/exact sets and original383 typed rows, full new-tree modes and retained old62-mode failure. It never calls run_r2 or reruns tests. Fixed exclusion `independent-audit-coordinator` includes that directory itself and its descendants. Host checks sealed root metadata before creating it; child checks the explicitly recorded parent-directory metadata transition caused by that fixed mkdir. Audit success does not release R2.

- AUDIT-LAUNCH.py SHA256 `f4ac719ab522a11f9ce449595c5329a29ad0147da1aa44bc6163d9b8bbbab1d6`
- AUDIT-READONLY.py SHA256 `8d69366f48c800edba0d4b8f7bdd394a72dec461c10cf0a6c36279b10e242911`
- AUDIT-CHECKS.py SHA256 `0d5f727e86eddc982c19b3070319036c8bd9bd80ddb7827120fdf727de586911`
- AUDIT-BOOTSTRAP.txt SHA256 `798afe1a5bfa6e8487b546c2ce065844528bba9eab14d4743a0b5052a43d817b`
- AUDIT-READY-COMMAND.sh SHA256 `33ec0b94e22178f18b6864ac7777951a9bbbfd52534d4c7774f06f0272e3a2c4`

After independent hash checks, run from the execution root: `/bin/sh prompt-exports/v25-m1-recovery-r2-20261112-03/AUDIT-READY-COMMAND.sh <DELIVERY-MANIFEST-SHA256>`. Output directory must be absent. The ready script supplies exact sanitized wrapper environment and approved interpreter flags. Manifest hash is delivered separately, avoiding circular self-hashing. No audit execution, selfcheck, additional test or general review occurred. Coordinator owns release; work stops at delivery.
