# r18f FULL bootstrap budget diagnostic and successor plan

## Authorization and scope

User authorized: “先做正式启动环境下的小规模诊断，确定预算修复方案，再处理归档与新 lane”. This supersedes the preceding investigation's read-only prohibition on new diagnostic execution. It does not authorize silently changing frozen source/resource semantics. Diagnostics use new private evidence, never consumed r18f run-01. No provider/PG, Rust compilation, cleanup, archive packing, source patch, milestone acceptance, staging or commit is part of the diagnostic phase.

## Execution design

- Root: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`; branch `v25/m1-b1-closeout-2026-11-15`, HEAD `324ca739`.
- Frozen source: 752 files, aggregate `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`; regression `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`.
- Reuse `m1_b1_outer.full_entry_argv` unchanged, including pre-site `-I -S -B`, same-PID exec to site `-I -B`, original closure checks and persistent import finder/audit hook. Pin existing `r18f-device-refresh-01/qualification/PYTHON-CLOSURE-R18F.json` by bytes/hash.
- New diagnostic payload imports the actual worker module and original regression/source-control modules without invoking full main. Run original E11 preflight then original `sql_witness_controls` in a new EvidenceStore. No monkeypatch, tracing, writer replacement, budget modification or injected origin allowlist. This matches bootstrap/closure but does not reproduce full A2/A3 history or original stack depth.
- Arms in separate processes, sequential: low (no artificial allocation); below (touch/free 1.5 GiB); above (touch/free 2 GiB + 128 MiB). Observe actual ru_maxrss rather than assuming requested allocation equals peak. Proceed beyond low only if its outcome is interpretable; stop on monitor abort or unexpected failure.
- A host supervisor independently samples /bin/ps every 0.25 s, enforces <=90 s per child, <=3 GiB sampled process-group RSS, >=8 GiB filesystem free, <=64 MiB diagnostic allocation on disk, and terminates only its own process group on a violation. Child runs under macOS sandbox-exec with network denied. The only environment passed is the FULL bootstrap allowlist; no provider/PG credentials.
- Private diagnostic directory and homes 0700; all new files 0600; O_EXCL evidence writes. Both stdout/stderr retained privately because bootstrap prints its sanitized environment and arguments. Start supervisor detached, inspect terminal result after short nonblocking launch.
- Capture pre/post actual ru_maxrss, current RSS via external monitor, elapsed wall time, full sanitized exception cause/context (including suppressed context), traceback file/function/line only, `_LAST_OBSERVATION` counters, input hash and observation-file presence. Do not write diagnostic failure output through a poisoned EvidenceStore.
- Verify all frozen source bytes before/after and closure hash; verify source import state/bootstrap events. Results are diagnostic evidence, never B1 acceptance or qualification replacement.

## Evidence locations

Batch 01: `prompt-exports/v25-m1-b1-r18f-bootstrap-budget-diag-20261118-01` (bytearray touch/free; low, below, above). Batch 02: `prompt-exports/v25-m1-b1-r18f-bootstrap-budget-diag-20261118-02` (anonymous mmap touch/close; low, above). Used scripts and results in batch 01 were not rewritten for batch 02. `02/derivation.json` records the narrow diagnostic changes.

Each arm retains `admission.json`, `started.json`, `memory-before.json`, `diagnostic-result.json`, `monitor.json`, `supervisor-result.json`, private stdout/stderr, and original SQL witness evidence. Script/payload/closure identities are pinned in admission. Batch 02 also contains the proposed unapplied patch and its identity JSON.

## Execution review and disposition

One initial Oracle request failed before provider execution because ignored diagnostic files were auto-selected but unindexed. Removed those two invalid selection entries and supplied exact local files as attachments on one bounded retry. In the retry, `claude-opus-5-5` completed; `gpt-6-astra-fast-xhigh` failed on the transport's 1,048,576-character input limit. This is one completed review, not two independent approvals. Export: `prompt-exports/oracle-review-2026-11-18-233814-new-chat-9f2d8e-44d8.md`.

Applied before any launch: explicit supervisor `sys.dont_write_bytecode=True` in addition to -I -B launch; two-stage/same-PID bootstrap and exact closure/payload validation; persistent-finder validation; preflight within captured exception handling; actual-peak `arm_valid`; preconditions before arm creation; tolerate transient missing entries during disk sampling; detached new session, stdin null and exclusive private logs. Retained fixed bounded allocations with actual arm validation instead of assuming peak-baseline subtraction equals current allocation. Low baseline was measured before larger arms. Reviewer's PASS/exit-0 continuation applies to low/below; above is an expected-negative diagnostic and correctly returns 10. No gate acceptance uses that exit code.

Batch 02 addresses a limitation found in the first actual results: freed bytearray pages remained in sampled current RSS. Anonymous mmap.close explicitly unmapped them, followed by a 0.75-second observation interval. It does not alter project modules/guards or their globals. Both scripts passed AST syntax checks; all arms ran under the same supervisor limits.

## Results

All five child processes terminated; every supervisor recorded `bootstrap_ok=true`, one pinned finder, `monitor_abort=null`, `remaining_group=[]`, exact 752 source hashes and unchanged closure. PASS controls completed all 15 SQL-witness checks; expected negatives failed on the first positive sample. No PG/provider/build ran.

| Batch / arm | ru_maxrss before call (B) | SQL-control elapsed (s) | Outcome | First observation |
| --- | ---: | ---: | --- | --- |
| 01 low | 62,455,808 | 1.0413 | PASS, 15 checks | Present |
| 01 below | 1,673,003,008 | 1.0035 | PASS, 15 checks | Present |
| 01 above | 2,344,042,496 | 0.0414 | Expected FAIL, ResourceError | Absent |
| 02 low | 62,423,040 | 1.0274 | PASS, 15 checks | Present |
| 02 above / unmap | 2,343,911,424 | 0.0448 | Expected FAIL, ResourceError | Absent |

In batch 02 above, three post-unmap external samples were **62,210,048 B current RSS**, at +0.1649, +0.4554 and +0.7294 seconds from recorded close. The retained `ru_maxrss` remained **2,343,911,424 B**. Thus the lifetime check rejects even after the current footprint falls to about 59.33 MiB. External sampling missed the brief high peak in that arm (sampled max 1,363,050,496 B); the direct recorded lifetime peak captured it. These metrics must remain distinct.

Both above arms preserve this unmasked chain:

```text
ContractError: a4_witness_control_reason:parameters-lf-True
  __context__ = ResourceError: e11_evidence_budget
  actual guard raise: v25/harness/m1_a4_suite.py:204
  common.EvidenceStore.write:215 -> pathlib.is_relative_to / parent traversal
  _LAST_OBSERVATION.guard_calls = 2048
  original_write_calls = 1
  original_scan_calls = 0; journal_calls = 0; canonical_calls = 0
  original_file_calls = 0; fsync_calls = 0; unexpected_calls = 0
  terminal_error = ResourceError; native_profile_verified = true
```

This resolves the **diagnostic** first-check boundary: path/parent handling before scan/encoding/open, not the previous Oracle prediction of the local secret-scanner visit. `_native` completed before the profile guard rejected. Native/preflight state was clean. Total control elapsed was below 0.05 seconds against a 180-second wall budget, and actual peak was above 2 GiB, identifying the RSS limb in these reproductions.

All five first-input hashes equal the original r18f hash `8ce5e711c4ef76f604e3f83a3595903700e08194d808b7f3fbae72e7578d847f`. Above arms contain exactly `input-log` and `a4-server-log.txt`; low/below also publish observation and witness. This matches the original r18f artifact boundary without changing source or relying on a stand-in parser/writer.

**Conclusion:** The lifetime-peak mismatch is now experimentally sufficient under the actual FULL bootstrap/approved closure and original writer. Attribution of r18f to it is strongly supported by its earlier 2,914,811,904 B sampled peak and identical sample/failure boundary. The original historical exception remains unavailable; these executions do not recover it. Diagnostic stack depth was five writer-entry frames, and prior A2/A3 heap/history was simulated by allocation rather than replayed. No claim that all original environment/history alternatives have been eliminated is needed for the demonstrated repair requirement.

No source changed: old aggregate remains `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`; regression remains `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. Source suite SHA is `7c4a3959791c211907e32a30649ca0d2c1b7ea41ab436b7beca8f45514c4c2bc`. Actual constant is line **49**, correcting earlier investigative references to line 46; the guard remains line 204.

## Budget repair decision and next gates

The selected proposal is a fixed **4 GiB whole-worker lifetime peak** for E11, changing exactly the declared resource value and the enforcement constant while preserving all checks. See `docs/reviews/v25-m1-b1-e11-lifetime-rss-4gib-proposal-2026-11-18.md` for the exact unapplied two-line patch, candidate hashes, normative amendment, seven-domain qualification matrix, and archive/successor sequencing.

This resolves the design choice but does not silently supersede the earlier source freeze or the explicit instruction to retain A4's 2 GiB field. Applying that resource exception is the remaining decision. The concrete patch is ready; no code/qualification/pack/PREPARE has been performed. Old consumed evidence and protected archive chains remain intact. B1 remains UNVERIFIED; M1 INCOMPLETE.
