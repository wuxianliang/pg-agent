# R4 original eight: stopped on late comparator import

R4 INCOMPLETE / B1 UNVERIFIED / M1 INCOMPLETE / PG NONE. One actual attempt stopped at the first unexpected child failure; no retry or source fix. Root independently accepted failure localization and cleanup only.

Execution root: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`; binding `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`; branch `v25/m0-baseline`; HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. Full pre-run porcelain is retained privately in `GIT-PORCELAIN-BEFORE.raw`; unrelated changes preserved.

Candidate743 source `656e59b95e595c6a6d6c76e4d93ccdb53f235890355d0f165d92fd0b121969fa` remained equal before/after. Freeze `3056f00ebf7feb863dda3b9f737f308ced4330146b4dc24081464fd2e69a063a` holds4036 current typed readset rows,5187 protected rows and10 exactsets. Current revalidation and original driver AFTER agree;1754 inherited readset rows retain metadata/size-only scope, including original1095 p0 non-read_paths files. No payload proof is inferred for them. Concurrent R5 private root was excluded from all membership scans.

| Segment | Actual exit | Recorded checks | Status |
|---|---:|---:|---|
| baseline-before |0|—|One fresh identity capture|
| snapshot-start |0|1|PASS_EXECUTED|
| static |0|8|Original expected outcomes retained|
| file-boundaries |0|16|Original expected outcomes retained|
| stream-schema |0|24|Original expected outcomes retained|
| tiny-comparator-journal |1|0 of7|ModuleNotFoundError before first check|
| qualification-rejections |—|0 of9|UNRUN|
| compact-metadata |—|0 of2|UNRUN|
| snapshot-after |—|0 of1|UNRUN|

49 of68 checks have original recorded outcomes, including expected rejections and exact recorded reasons. Their full IDs/results and the19 unexecuted IDs are in FAILURE-SUMMARY.json; original68-ID index is unchanged. Six of9 segments launched; four complete original controls, five attempted. Exactly3 of the4 planned identity captures completed (baseline, snapshot-start, static import closure). The final snapshot capture is UNRUN; it was not replaced. INPUTS/source-metadata/tools BEFORE equal CONTROLS-START.

The exact failure is CONTROL-WORKER.py:211 → m1_a2_contracts.py:18 → v24/host/worker.py:32 → v24/host/db.py:19 → `import psycopg2`: `ModuleNotFoundError: No module named 'psycopg2'`. Child stderr952 bytes, SHA256 `13bb7c23cad513cc8b639eafabb7155f73b6b41d23f37bec09b76c3aadbaffa3`. This is a real original-comparator late dependency import failure under the approved base no-site entry; no comparator assertion, DB connection or business full execution occurred.

| Part | PID/PGID | Birth(sec,usec) | Elapsed ns | Exit / stderr bytes |
|---|---|---|---:|---|
|00-baseline-before|89604|[1794488359, 410453]|2073653166|0 / 0|
|01-snapshot-start|89614|[1794488361, 496528]|2590552542|0 / 0|
|02-static|89622|[1794488364, 101240]|1890624958|0 / 0|
|03-file-boundaries|89627|[1794488366, 5829]|103566959|0 / 0|
|04-stream-schema|89629|[1794488366, 125284]|132752458|0 / 0|
|05-tiny-comparator-journal|89631|[1794488366, 278159]|107282583|1 / 952|

Controller PID/PGID89603, birth[1794488357,906051], actual exit1, stderr0/SHA256`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`, elapsed13423068000ns. Every launched child and controller was reaped/group GONE, cleanup_errors[]; child timeout/cancel/resource/monitor/terminal evidence errors were absent. Raw complete argv, active guarded argv, cwd, sanitized environment, process birth, owner-source/raw pins and all terminal records are retained under runtime-v5. Failed child stdin was DEVNULL; no retry.

Original limits retained: group15s, total1800s, private128MiB, output32MiB, sampled RSS2GiB, free≥8GiB, controller alarm240s. Observed child max sampled RSS439779328 bytes, minimum sampled free27967819776 bytes, max sampled private batch11694080 bytes. RSS is sampled, not a hard allocation ceiling; generic owner scratch thresholds are not claimed as128MiB enforcement. Controller resources() separately checked R4 allocation/output limits. No full resource qualification, producer/seal, compile prefix, PG/provider/Cargo/prior batch was executed.

Original file-boundaries negative fixtures remain intentional0644,0640,0755, symlinks andFIFO; no chmod repair was applied. Tiny journal negativefixture was never reached. Original738/739/735 artifacts remain read-only. Historical738→current743 mapping is byte-only730unchanged/8modified/5new/0deleted; strict current743 comparison is a separate fresh identity/metadata predicate.

The accepted external declaration is4670303 bytes, SHA256`9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab`, at the explicit external-binding root; all3 executed captures received it explicitly. R1/R2/external/R3/focused-entry prerequisites were not replayed.

Next correction is private preparation only: route exactly tiny-comparator-journal and qualification-rejections through existing qualified full_entry_argv(layer=worker), pinned135-file closure25793/SHA18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da, and a small root/worker/freeze-checking shim. Full bootstrap requires PATH=/Users/wxl/.local/bin:/usr/bin:/bin, TMPDIR=/tmp, no R4_DEADLINE_NS in these two child environments, and same-PID pre-site-I-S-B→site-I-B. Other7parts/four planned captures stay base/default. Qualification also imports comparator at m1_b1_resolutions.py:89 before its expected tiny-set rejection. Original8/68 bodies/IDs/reasons/finiteowner/OSguard/source/defaultentry remain unchanged; no full test flags or PG owner. Root authorized NEW runtime-v6 static preparation only; a later fresh batch needs root review/release.

Private evidence: `prompt-exports/v25-m1-recovery-r4-20261112-01/runtime-v5/`. Failed manifest: `FAILED-DELIVERY-MANIFEST.json`; raw SHA is supplied in delivery. Original success-only audit remains UNRUN/inapplicable; no failed-batch audit framework or audit replay was built. Root requested raw/source/external/current-readset evidence only and owns disposition.
