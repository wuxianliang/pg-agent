# v25 recovery R2 result — failed delivery, 2026-11-12

**R2 delivery FAIL: private0700 contract violated.** The single executed focused batch returned 0 and passed exactly 59 dependency controls, but sealing found 62 synthetic fixture intermediate directories at 0755. Top-level private root is 0700; this does not satisfy the stipulated all-private-directory contract. Root explicitly directed preservation without chmod, retest or source edit. No R2 release, qualified seal, B1 acceptance or M1 completion is claimed. B1 UNVERIFIED / M1 INCOMPLETE / external device UNBOUND / PG owner NONE. The accompanying independent audit is **UNRUN**, and checks failed-delivery integrity only.

## Scope and immutable identities

Frozen plan §§3.3.2, 3.17 D1, 6.2; plan SHA256 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6`. R1 entry05 was released by coordinator for R2 admission only. Upstream source740 `e60575859f9635e32353a9885bae3832a96b02d23577e761c3b79c5dfca8b6c5`; R1 freeze `c32040f7eb148fc181575692c01c90a99af4df9eb745bd8c1dfee832cb405b6e`; manifest `571a2425ff2898f998c028e4956a3b5b6bfdf4d64bbab876f615253367922f42`. Original entry01–05 private/report files remain unchanged. No sealed entry05 launcher was invoked against changed source.

Current source740 before = after: `e2c0e68d8beefacc8fb94d3a83dc5add48d744e008d50e93ddaff01081564f98`. Exact three changed source files:

| Path | Bytes | SHA256 |
|---|---:|---|
| v25/harness/m1_b1_contracts.py | 13182 | 0aa8b52cd39a4c480a9265a4c876b213f29cd8da4817afe5bae1620e4a9c0f82 |
| v25/harness/m1_b1_phase_facts.py | 50188 | ef53dee3f06de4082c10e11b16cd13eea00709989f8addd0fd7bd3752e3b14da |
| v25/tests/test_b1_recovery_controls.py | 48102 | b7018d5eacd7688ab7a6947997136622761fbf0b6f742c346d8d748d251f47aa |

`FROZEN-v2.json` SHA256 `2193f227ff4985fe1f147738ad81187a2db369d703314ca822320cbe0876b2ee`: 889 full current readset records and 930 immutable predecessor records, with bytes/stat/uid/gid/nanosecond metadata/xattrs. Original entry05 IMMUTABLE-AFTER's 383 typed predecessor rows and exact entry01–04 sets were actually revalidated before freezing; entry05 including its coordinator audit was captured separately in the 930. `driver-01/AFTER.json` records exact source/readset/predecessor equality after the batch. Source `.candidate` byte copies were made before execution and remain exact. Root independently re-read all 740 entry05 baseline files and reported exactly these three changes, confirming original verifier, old consumers and other protected baseline bytes unchanged.

## Implementation and 59 actual controls

`dependency_context()` copies the real checksum-approved `DependencySources.manifests` into an immutable tuple/frozenset context. It derives digest/package/file counts without I/O or input/markers_seen mutation. Exact four-field snapshot validation rejects bool as int, requires approved hash/counts, sorted unique package-member marker strings, and validates both sides. `dependency_transition()` permits before-marker subset of after-marker. `_command_files()` changes only that dependency equality: final/builder typed equality, intent, argv/policy, admission/ACK/hardlink, original terminal/raw/cleanup checks remain. Existing evaluate/consume calls still run original `builder.assert_stable()` and original verify. No adjacent-row equality/subset rule, label exemption, home preseed, R3 prefix/readset/memory/producer work or new seal path was added.

The actual approved manifest SHA is `007246714b5f3624c31c7c1115688844a64fa1cb8ba5c933dbfd2af1075d59a9`; actual archive-derived counts are 125 packages / 7997 files. Only checksum-approved crate archives were read to construct manifests; no prepared-home clone/unpack/mutation, Cargo, archive-manager restore/pack, business child, PG, provider, network or Git write occurred. Focused synthetic trees call the original unmodified verify method. Synthetic command artifacts explicitly use `SYNTHETIC-NOT-EXECUTED`; they did not execute commands or mint seals.

| Executed control group | Count | Result / exact rejection scope |
|---|---:|---|
| Historical original 0→125, equal empty/full, partial growth, removal | 5 | PASS; removal b1_dependency_marker_removed |
| Sixteen malformed snapshot mutations on each side | 32 | PASS; exact manifest/count/marker type/set/closed-fields reasons |
| bool versus approved count 1 | 2 | PASS; precise packages/files type rejection |
| Original verify partial/full growth and cross-observation rollback | 3 | PASS; rollback a1_dependency_marker_removed |
| Original verify bad marker bytes, ordinary file change/removal/addition, directory removal/addition, unapproved package | 7 | PASS; exact original marker/source/directory/package reasons |
| Lawful receipt alone and mismatch against original verified tree | 2 | PASS; real-tree mismatch b1_response_length |
| Full synthetic _command_files growth/equality and builder/final, intent/final, dependency, terminal, raw, guarded-argv disagreement | 8 | PASS; exact b1_response_value / b1_dependency_files / b1_phase_command_terminal / b1_phase_command_raw reasons |
| Total | 59 | All passed in one executed batch; permission qualification FAIL remains |

Exact ordered IDs, expected and actual reasons: `EXPECTED-59.json` and `controls-01/RESULT.json`. Rejection tests catch the specified ContractError only. Pure input/manifests/markers_seen invariance was checked before/after. The guarded-argv negative is rejected at intent/final equality; it is not fresh runtime admission proof. The receipt-vs-tree test deliberately proves the pure helper alone cannot certify tree bytes. No current full or compile-prefix acceptance is inferred.

Historical regression input: original `prompt-exports/v25-m1-b1-driver-parity-compile-only-20261111-01/batch/commands/probe-metadata.json`, 9393 bytes, SHA256 `7014e9c3cd86cb2358f98cd1e738b462c6e56086e39a46a22f9c349d0a784f86`; explicitly labelled historical witness, never new seal. The investigation's later pgnum-control-full copy is no longer expanded; it was not restored or silently substituted as that exact file. This retained original historical receipt independently contains the actual 0→125 transition with the same approved manifest. R1 code preservation was mechanically checked: removing only run_r2 and restoring the previous module docstring reconstructs the exact entry05 test bytes, SHA256 `fde98e2d242225628f7ecba4a12ba09fba1226218c8918d39c2d66089e78f98d`. R1's historical subset PASS is retained but was not rerun or upgraded to new-candidate acceptance.

## Actual execution / resource / cleanup evidence

Cwd: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.

Actual full argv/environment are retained in `driver-01/COMMAND.json`, its original owner intent, and `FROZEN-v2.json`: approved Python `-I -S -B -c <BOOTSTRAP-v2.txt>` plus explicit physical root, CONTROL-v2 path/size/SHA. Actual guarded argv prepends original sandbox-exec network profile. `sys.orig_argv` is stored separately from rewritten payload argv in both host command and child stdout. Sanitized explicit environment includes UID501-bound CF value `0x1F5:0x19:0x34`; no inherited credentials. Original host finite owner monitors outside guard; actual control child executes inside original guard, and a Python hook denies business spawn/network and out-of-private writes.

Driver PID/PGID 88485, birth [1794470949,410655]. Actual child PID/PGID 88546, parent88485, birth [1794470950,969647], UID501. Launcher tool exec session28790 exited0; original owner actual child exit0, stderr size0 / SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`. Owner elapsed7789431542ns; inner measured controls7.459878624998964s. Original terminal: leader_reaped=true, group_gone=true, group_observation=GONE, found_after_leader_reap=false, cleanup_errors=[], terminal_evidence_errors=[], no timeout/cancel/resource/monitor failure. Driver's own reap/group cleanup was not separately monitored and is NOT claimed as a second owner terminal.

Original group limit15s, driver240s, total batch budget1800s, private128MiB, output32MiB, RSS2GiB, free≥8GiB. Original sampled peak group RSS286081024 bytes; sampled minimum free12507648000 bytes; sealing summary allocation2850816 bytes at that observation. These are focused control-window facts, not full/B1 RSS qualification. Logs retain original samples/limits/raw bytes.

## Permission FAIL and minimal future correction (not applied)

`MODE-OBSERVATION.json` enumerates all 62 nonconforming directories with actual0755 modes; top root0700; files remain0600. No permission correction was performed. These modes make this delivery FAIL the private0700 contract regardless of 59 behavior PASS rows. The effective inherited umask value was not captured and must not be backfilled.

Static locations: `v25/tests/test_b1_recovery_controls.py:555` put() parent creation; `:620` tree() nested source creation; `:655` command_fixture() nested batch/request/ack creation. Path.mkdir(parents=True,mode=0700) gives the explicit mode only to its final component; missing intermediate parents use default creation mode filtered by the process umask. `CONTROL-v2.py` and `LAUNCH-ONCE-v2.py` did not establish umask0077 before fixture creation. This is the observed fixture-directory permission seam, not evidence of approved-home mutation or a dependency-helper defect.

Minimal future candidate suggestion: establish umask0077 in the bounded private execution child before any fixture mkdir (restore only when leaving that owned scope if needed), and require an exact all-directory0700/all-file0600 check before writing a PASS result. Use a new private batch/freeze and new evidence if explicitly authorized; never chmod or reuse this sealed tree to manufacture prior compliance. No source or private launcher correction is applied here.

## Preparation failure, review and remaining boundaries

Initial private freezer used unavailable os.listxattr/getxattr despite the original archive_xattrs helper documenting this interpreter limitation. Actual utility exit1/traceback is preserved in FREEZE-FAILURE-01.*; provenance is a transcription of tool chunk69de3a (no original redirected raw capture existed). PID/PGID/birth/reap/group/errors were NOT_CAPTURED and were not invented. No FROZEN.json or control run existed then. Root explicitly classified this as a PRIVATE API mismatch and authorized an append-only static correction. META.py/META-v2.py and old unrun scripts remain; new META-v3.py copies original archive_xattrs function bytes with ctypes/base64/require and original1MiB/16MiB bounds, without omission/fallback. QUALIFY-FREEZE-v2 then actually exited0; still-unstarted ONE control batch was consumed exactly once. No runtime failure was auto-fixed or retried. Earlier tool-dispatch/read-only listing errors are separately recorded in PREPARATION-OBSERVATIONS.json.

One bounded Oracle review attempt: both lanes aborted before send due stale R1 selection-cache paths; zero opinions, no retry. Root's fresh reviewer report `docs/reviews/v25-m1-recovery-r2-scope-review-2026-11-12.md`, final SHA256 `aad172f74bb90f48d1d3ef5aa825c5ac7bd892a654672f3c304b539adac1be53`, found no material source defect. Root accepted its static dispositions on exact three pins, retaining timing/runtime limitations; reviewer did not execute controls. This does not accept the permission failure or release R2.

Old consumers remain byte-identical and retain exact dependency equality. Audit:

| Consumer | Actual producer / labels / call order | Marker-state conclusion / disposition |
|---|---|---|
| suite.verify_assertion:200 | B1Build.command; replay_chunk b1-p{0,4300}-{chunk:03}-rust/original, native b1-native-{stem}-{index:02}, Cargo normalization b1-normalization-{index}. test_b1_contracts compiles first; compile graphs include probe-metadata plus approved build/test compilation; run_formal_candidate then _run_case_phase→run_cases→run_native→later assess_complete/verify_assertion. | Historical metadata shows0→125 before these consumers. Actual current full marker saturation is UNMEASURED; normalization IS Cargo. No new applicability proof/callsite controls authorizes widening. Preserve exact equality. |
| resolutions.command_facts:72 | A2 a2-full-224813; A3 a3-full-762, rust-holder-python-contender / rust-holder-tamper-{digest,whitespace,false}, python-holder-rust-contender, regenerate-fixture-seed-{0,1}, required-check-mutant-build/replay. Producers m1_a4_suite.run_regressions, test_m1_a3_journal.python_holder_pair, m1_a3_review_controls. run_prior follows compile and case/native phase; original order is A2/A3→python holder (also produces unreferenced python-release-rust-append)→regeneration→response drift→lock pairs→required mutant build/replay. Sealed A2/A3 evaluation invokes uncached consumer after live run; later resolution consumption preserves seal path. | Required mutant build IS Cargo. Static prior metadata/extraction order supports leaving old rule intact, but no current full marker-state execution was proved. Preserve equality and original b1_regression_command:<label> reason; no old-consumer edits or applicability PASS claimed. |

No R3 work, original8controls, B1Inputs.capture, current full, PG/provider/Cargo/network, restore/pack, v24/vector/oracleSQL or Git writes. SQL_LOAD_ORDER=N/A: no SQL added. No stage release or move to R3.

## Independent failed-delivery integrity audit — UNRUN

Private AUDIT-LAUNCH.py uses original host owner outside guard; original OS guard wraps the read-only audit child. Child denies writes/spawn/network before project imports; manifest/self/helper hashes are pinned before imports. It checks exact private set excluding only its fixed independent-audit-coordinator subtree, full current metadata/xattrs, all frozen readset/predecessor records, original383 immutable rows/exact sets, real executed command/argv/environment/raw/owner terminal/identity, exact59 IDs/reasons, independently archive-derived approved counts/hash, and the unchanged62-mode FAIL. It emits integrity only, with R2_release=false and private_mode_qualified=false. No tests/sealed old launcher are rerun.

Launcher SHA256: `433c11e35eacb2d35f0f83e7bcc40c97cb97ec21f66d7a7900884b7206bcfa1e`.
Child SHA256: `660a3114f066c939cb2727ed80680a8e62493cb4e16a6f4e809e7a160f86ec5f`.
Bootstrap SHA256: `c28c8c98b9445248fc556b811fd2bcb2aebd6c96564675a6541b175a1aca34ec`.

Invoke only after independent hash checks, using approved Python -I -S -B, an explicit environment exactly matching META-v3.env(wrapper-home), from the execution root: `AUDIT-LAUNCH.py <launcher-SHA> <DELIVERY-MANIFEST-SHA>`. The manifest SHA is supplied outside the report to avoid circular self-hashing. Output directory must be absent. Audit has not been run or self-checked by the implementation agent. Root decides any future work; this report seals a failed delivery.

## Named post-batch coordinator mutation and final active audit

After the already stable batch AFTER, root changed ONLY the dynamic coordination-log R2 table row to FAIL62modes via apply_edits operation `F57CC460-E9F2-4C7C-A378-15724F067809`. This caused the first sealing attempt to exit1 before creating a manifest; actual traceback/provenance and NOT_CAPTURED process/cleanup fields are preserved in `SEAL-FAILURE-01.*`. No frozen/original/current log was restored or rewritten. Root explicitly authorized this append-only sealing adjustment for failed-delivery integrity, and independently confirmed exactly1 difference among889 current rows.

Frozen log and execution-AFTER log are identical: SHA `e6cc4ac7b9d52d34c7b284ef8c7bbccadd8552e9ccfd3f5354ee80d1bd1b05f9`, size22353/inode218874953. Current root-mutated log: SHA `de4538f5ebcbcacfff19bc8223b79b3626ad2e77c2d465aafd652e38eccb64d8`, size22661/inode218880609, mtime1794471637310718644/ctime1794471637310894312. `POSTBATCH-COORDINATOR-MUTATION.json` binds the complete old, AFTER and current stat/xattr/hash rows and root authorization. All other888 rows remain exact. Live frozen readset differs1; **no current readset stability PASS** is asserted. Original batch before/AFTER equality remains unmodified.

Active audit files are the new v2 files below; prior audit drafts remain UNRUN and preserved. The active host/child validates the exact named difference and all other full metadata/xattrs, without generic drift allowance, source fix, chmod or tests. Both current log binding and original AFTER equality are checked before and after audit reads. The audit still certifies FAILED-delivery integrity only, explicitly private_mode_qualified=false / R2_release=false.

Active launcher `AUDIT-LAUNCH-v2.py` SHA256 `f91c8ad348fbf584e34b0d794bf291fa83b0b4e81f8b5ec9dcfb6e7f9c6bb790`.

Active child `AUDIT-READONLY-v2.py` SHA256 `2452681bb055ed2335f367c1f55d2b36de99eb5b95cd02ccabbc213404662144`.

Active bootstrap `AUDIT-BOOTSTRAP-v2.txt` SHA256 `7a9194a54423154e3028b740309a8a69860f830e05eab73b21a3f8b226af7c0e`.

Use the same exact sanitized wrapper environment and approved Python flags documented above, with `AUDIT-LAUNCH-v2.py <active-launcher-SHA> <DELIVERY-MANIFEST-SHA>`. All audits remain UNRUN. Pre-addendum report SHA256 `cb3f140f680c08b1a20a836ddcb0da755cf645f5d585b6c29d07f1b9bc72bda9`; this named addendum supersedes only the earlier audit draft pointers and any interpretation of batch readset equality as current live equality.
