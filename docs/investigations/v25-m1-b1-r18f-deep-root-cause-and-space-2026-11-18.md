# Investigation: r18f FULL1 failure root cause and disk recovery candidates

> Follow-up after user authorization: the formal-bootstrap diagnostic now reproduces the RSS failure with unchanged source, including after explicit unmap lowers current RSS to ~59 MiB. See `docs/investigations/v25-m1-b1-r18f-bootstrap-budget-diagnostic-2026-11-18.md` and the concrete resource-amendment proposal `docs/reviews/v25-m1-b1-e11-lifetime-rss-4gib-proposal-2026-11-18.md`. The read-only findings below describe evidence available at that investigation's close; their “no reproduction” statements are historical, not the latest diagnostic status.

## Summary

Investigation complete within the read-only scope. Two defects are established: E11 checks a 2 GiB process-lifetime peak inside a B1 worker allowed 4 GiB sampled current RSS, and the witness wrapper/terminal emitter discard the underlying exception evidence. Lifetime RSS is the leading explanation for r18f, but the exact historical initiating check remains unproven; no full-writer or high-memory reproduction was run. B1 remains UNVERIFIED, M1 INCOMPLETE, and r18f is consumed.

Latest inventory: 12,184,977,408 B free, 4,251,856,896 B below the existing combined launch requirement. Three old preparation trees occupy 10,166,870,016 allocated B, but none is established as immediately reclaimable; one is positively pinned. Host Chrome caches were about 4.38 GiB at an earlier sample and can refill. No source/evidence/cache was changed, deleted, compressed or relocated; this report is the only task output.

## Symptoms

- r18f FULL1 ended around 2026-11-18 22:06:45 +08:00 after 4314.041 seconds. Worker status FAIL/exit 1, reason `a4_witness_control_reason:parameters-lf-True`; compiled=true, fixture_launch_attempted=false, pg_completed=false. B1 has not passed and M1 is incomplete.
- Owner validator rejected the result at `postflight.original_outer_terminal`; guardian error=null, cleanup.abort=false, all_registered_gone=true, errors/signals empty. The 278 nested terminal records verify; 281 registered groups were gone. This is not the previous parent-loss abort.
- The first SQL witness sample has only input-log and a4-server-log.txt, each 5945 B and SHA-256 `8ce5e711c4ef76f604e3f83a3595903700e08194d808b7f3fbae72e7578d847f`; no observation/witness JSON.
- Entry preflight reports clean=true, dirty=[], native_matches=true. The current producer order invokes sql_witness_controls before copy_order_controls. The old copy-order contamination hypothesis is not established for this run.
- The final label masks a ContractError from A4Witness.finish. The original error may originate in parsing/record construction or before/during first evidence publication; missing observation output alone does not identify a specific E11 guard.
- Source remains 752 files, aggregate `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`. m1_b1_regression.py stays byte-frozen at `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`.

## Investigation Scope and Inputs

Worktree: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.
Branch/HEAD: `v25/m1-b1-closeout-2026-11-15` / `324ca7396b7f72ce5de8555766162bed618a630f`.
Lane L: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-full1-release-01/lanes/full1`.

Primary reports already read by coordinator:

- `docs/investigations/v25-m1-b1-r18f-full1-a4-witness-failure-2026-11-18.md`.
- `docs/reviews/v25-m1-b1-r18f-full1-failure-independent-review-2026-11-18.md`.
- Historical comparison: `docs/investigations/v25-m1-b1-r18c-full1-a4-source-controls-failure-2026-11-18.md`, `docs/investigations/v25-m1-b1-r18d-a4-source-control-order-fix-2026-11-18.md`.
- Space/preservation authorities: `docs/reviews/v25-prompt-exports-archive-policy-2026-11-11.md`, `docs/investigations/v25-m1-b1-r18d-host-cache-cleanup-2026-11-18.md`, applicable AGENTS.md and v25 closeout/reserve plans.

Direct evidence under L: `run-01/guardian/batch/{result.json,failure-context.json,a4-e11-entry-before-source-controls.json}`, `sql-witness-controls/1/{input-log,a4-server-log.txt}`, phase facts, original owner/guardian terminal records and launch.log. Do not rewrite them.

Initial hypotheses to test, not conclusions:

1. Parser/record assembly rejects the otherwise identical synthetic sample under the full worker's state.
2. Entry preflight omits a writer precondition or observes it at a different scope/time; first evidence publication can reject even after clean entry.
3. A path-length, recursion/depth, frame/profiling, environment, or prior-phase state difference makes isolated qualification pass while full-lane invocation fails.
4. Native installed closure/device rebinding is implicated only if direct evidence links it to the failure; identical source and input bytes alone do not establish or eliminate this.

Disk scope: report apparent and allocated sizes where meaningful; identify hardlinks/clones/sparse data and open-file caveats; distinguish regenerable host caches from pinned source/tool/cache inputs and consumed-run evidence. No deletion, compression or archive rewriting in this workflow. A space-saving recommendation must include exact path, measured size/time, dependencies, reproducibility/preservation requirements, expected reclaim uncertainty and whether later authorization is needed.

## Background / Prior Research

External triage: no git archaeology or web research is currently required to explain the known failure; workspace code and preserved evidence are primary. A narrow read-only external probe measured host caches before context building (session `CE39EE61-EDF3-49BB-BC59-3A08D65F0909`, completed). Further external lookups require a concrete unresolved question.

External probe measurements at 2026-11-18 22:41 +08:00 (coordinator spot-checked du/statvfs at 22:42):

| Exact candidate | Allocated bytes (probe) | Assessment |
| --- | ---: | --- |
| `/Users/wxl/Library/Application Support/Google/Chrome/OptGuideOnDeviceModel` (version `2025.8.8.1141`) | 4,269,944,832 | Re-downloadable model; current version was recreated at 20:18:44, after Chrome started at 20:03:55. Refill was observed once; its future timing is not guaranteed. |
| `/Users/wxl/Library/Caches/Google` | 431,230,976 | Chrome HTTP/code caches, active writes; eventual re-download and open-file caveats. Coordinator remeasurement was 421,356 KiB, showing ordinary drift. |
| `/var/folders/s7/nqsvqzc17pz9bh_71pfc2nv40000gn/C/com.google.Chrome.helper` | 5,095,424 | GPU/Metal cache, negligible benefit. |
| `/var/folders/s7/nqsvqzc17pz9bh_71pfc2nv40000gn/C/clang` | 0 (absent) | Nothing to reclaim at this path. |

The three Chrome targets total 4,706,271,232 allocated B (~4.38 GiB) at the probe sample. Apparent model bytes were 4,269,934,835; Chrome cache 413,712,731; helper 5,089,424. Chrome was running, so deletion would require later authorization and coordination to avoid immediate refill; unlinked open files may delay reclaim. No process was stopped and nothing was deleted or compressed.

Other host-cache observations: `~/Library/Caches` total ~0.81 GiB; CloudKit ~265 MiB with cloudd/bird active (not recommended as first-line cleanup because of sync/cache-state uncertainty); Homebrew ~38.8 MiB; remaining identified entries below 40 MiB. No full-disk or user-document scan was performed. Toolchains, Cargo, venv, PG data and prompt-exports were excluded from the external probe.

**Corrected admission calculation:** the probe initially compared only the raw 13 GiB limb. Actual FULL1 admission requires **13,958,643,712 + 2,478,190,592 = 16,436,834,304 B**. Coordinator measured free=12,508,844,032 B at 22:42, deficit=3,927,990,272 B. Even reclaiming all three measured Chrome caches would provide only about 0.78 GB beyond the combined requirement, before refill and APFS/open-file uncertainty. Do not call this ample headroom or guaranteed reclaim.

## Investigator Findings

<!-- Pair investigator owns this section. Append evidence, exact file:line locations, supported conclusions and explicit uncertainty. Include a disk-candidate table and rejected cleanup targets. Do not overwrite other sections. -->

### Read-only investigation results — 2026-11-18 23:17 +08:00

**Oracle reconciliation:** both lanes completed and were read through `End of Oracle group: 2 lanes above.` Lane 1 = `claude-opus-5-5`; lane 2 = `gpt-6-astra-fast-xhigh`. The budget-scope mismatch is confirmed; its attribution as the exact historical r18f trigger remains **supported, not observed**. The original exception chain was not recovered. **`guard_calls == 2048` remains unverified. B1 UNVERIFIED; M1 INCOMPLETE; r18f consumed.**

Binding verified: worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`, branch `v25/m1-b1-closeout-2026-11-15`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. All 752 current source files matched the sizes/hashes in the original `b1-inputs-before.json` source record, whose aggregate is `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`; regression SHA is still `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. No source/package/evidence modification, staging, commit, lane/PREPARE, PG/provider call, large allocation, cleanup, compression or relocation occurred. Only this section was appended. Three non-overlapping probes and their follow-ups completed before synthesis.

Path notation below is exact concatenation, not a glob:

- `ROOT` = `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.
- `R` = `ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`.
- `L` = `R/r18f-full1-release-01/lanes/full1`; `B` = `L/run-01/guardian/batch`.
- `Q` = `R/r18f-device-refresh-01/qualification`.
- Minified saved JSON references use `:1` plus a field name. Filesystem inventory values below are fresh read-only measurements, not newly written evidence artifacts.

### 1. Original exception and failure boundary

The original logs were inspected before any full-writer reproduction was considered. No such reproduction was run.

| Original artifact | Bytes | Preserved content |
| --- | ---: | --- |
| `L/run-01/owner/command.stdout` | 204,661 | Three bootstrap JSON records; embedded source in `orig_argv` is not an exception trace |
| `L/run-01/owner/command.stderr` | 0 | Empty |
| `L/run-01/guardian/worker.stdout` | 77,572 | Three bootstrap records and the masked FAIL result |
| `L/run-01/guardian/worker.stderr` | 0 | Empty |
| `B/failure-context.json:1` | 1,502 | `error=ContractError`, nine outer traceback frames; no cause/context or writer telemetry |
| `B/result.json:1` | 250 | FAIL/exit 1, masked label, compiled=true, fixture_launch_attempted=false, pg_completed=false |

The complete stdout files contain no traceback/exception-chain separators, `__cause__`, `__context__`, or `_LAST_OBSERVATION`. Owner/guardian terminal records likewise contain no recovered underlying exception. `owner/command-result.json:1` has `first_failure=null` and `discarded_tail_bytes=0`; neither asserts that the worker succeeded. `guardian/outer-result.json:1` has exit/classified_exit 1 and error=null; cleanup and 278 nested terminal checks succeeded, independently of business failure.

`v25/harness/m1_a4_contracts.py:959–966` creates a separate sample store and catches every `ContractError` from `w.finish()`. For the first positive sample `reason=None`, its replacement `require` necessarily fails. `ResourceError` inherits `Unverified`, which inherits `ContractError` (`m1_a4_suite.py:72`, `common.py:24–33`), so an E11 resource error can become this ordinary FAIL/exit 1. The emitter at `v25/tests/test_b1_contracts.py:95–101` saves only `error.__traceback__` frames and the replacement reason, not the chained exception; lines 100–101 explain the exit classification. `_LAST_OBSERVATION` is only process memory (`m1_a4_suite.py:252–253`). It cannot now be recovered from a terminated process by rereading these files.

`B/sql-witness-controls/1/{input-log,a4-server-log.txt}` are each 5,945 B and SHA-256 `8ce5e711c4ef76f604e3f83a3595903700e08194d808b7f3fbae72e7578d847f`. Both observation and witness JSON are absent. `A4Witness.finish` writes the server log, parses records, checks connections/startup PIDs and builds metadata before the first E11 write (`m1_a4_suite.py:480–495`); `validate_sql_record` follows that write (`:496`). Thus the immediate failure is before successful observation publication. The validator and real PG fixture are excluded as the immediate trigger; parser/assembly and pre-write E11/scanner paths remain relevant.

### 2. Confirmed RSS mismatch; historical attribution limit

| Domain | Actual code and threshold | Scope |
| --- | --- | --- |
| B1 owned and inner group | `m1_b1_process.py:18–21`; `m1_b1_outer.py:764–774`; 4,294,967,296 B | Sampled current RSS; guardian sums process RSS fields ×1024, including its required ownership domain |
| E11 SQL evidence | `m1_a4_suite.py:36`, `:46`, `:137`, `:204`, `:213`, `:250`; 2,147,483,648 B | `resource.getrusage(RUSAGE_SELF).ru_maxrss`, the worker's lifetime high-water mark, not memory attributable to the current writer |

The 3 GiB amendment explicitly excludes A4's 2 GiB field (`docs/reviews/v25-m1-b1-rss-3gib-amendment-2026-11-14.md:20`, `:85–91`, `:111`); the 4 GiB amendment changes only the B1 sampled budget and preserves non-B1 fields (`docs/reviews/v25-m1-b1-rss-4gib-amendment-2026-11-16.md:9`, `:17–21`). The code follows those separate authorities, but the E11 check runs in the same long-lived B1 worker after prior regressions (`m1_b1_suite.py:426–430`; `m1_b1_phase_facts.py:1013–1042`). Releasing A2 objects cannot reset `ru_maxrss`. A clean entry preflight does not check it.

All **4,752** saved heartbeat JSON files parsed; PID **58144** is present in **4,751** (absent only from `000000.json`). Exact current-RSS observations:

| `L/run-01/guardian/heartbeats/` file | Worker RSS B | monotonic_ns | Relative to A4 begin |
| --- | ---: | ---: | ---: |
| `004552.json:1` — first maximum | 2,914,811,904 | 7463688167000 | −204.346895166 s |
| `004559.json:1` — last of eight equal maxima | 2,914,811,904 | 7471754308916 | −196.280753250 s |
| `004742.json:1` — last before A4 | 1,575,665,664 | 7667177817041 | −0.857245125 s |
| `004743.json:1` — first after A4, post-A4 maximum | 1,567,277,056 | 7668161407625 | +0.126345459 s |
| `004751.json:1` — final heartbeat | 1,492,418,560 | 7676234033583 | +8.198971417 s |

`B/b1-phase-facts/a4-begin.json:1` records `7668035062166`; its mtime is 2026-11-18 14:06:37.276192 UTC. Maximum-sample file mtimes are 14:03:12.949714–14:03:21.005043 UTC. The sampled maximum exceeds 2 GiB by **767,328,256 B**. The final heartbeat is approximately 8.2 seconds after phase begin, not a measured E11 operation duration. The saved failure-context mtime is 14:06:45.263267 UTC.

These are direct `ps`-derived RSS observations, **not a saved `ru_maxrss` measurement** or proof of its exact value. They strongly support a prior lifetime peak above the E11 threshold, subject to the metric relationship on this macOS runtime. The same-process/scope mismatch itself is proven by code. If the actual `ru_maxrss` is above 2 GiB, an otherwise successful E11 writer cannot return success: unconditional checks remain after its write and restoration. However, the missing observation requires an earlier failure. Proving that the **first** resource check occurred before publication, or that it was the **historical** failure, needs telemetry not saved here. A lower-memory fresh process passing does not settle that question.

### 3. Parser, guards and alternative mechanisms

A bounded, write-free parser examination used AST-extracted unchanged parser bodies on the exact saved input, substituting an extracted reference `sql_events` binding for the local import. It created no EvidenceStore or project output and called no PG/provider. Result: **68 records, 4 connections, 52 statements, zero duplicate error statements, startup PIDs [103,104], 12 parameter-detail rows matching the expected four values**. This corrects the export's description of 13 transactions: the sample uses nine control readers, one service-reader case and two mutations (`m1_a4_contracts.py:953–957`). It weakens malformed input/parser logic as the cause; it is not a replay of the original mutable worker or a full qualification.

The relevant parser is physical-LF-only `a4_log_records` (`m1_a4_suite.py:340–353`), then `actual_sql_events`/parameter parsing (`:356–407`), not the reference parser's `splitlines()` implementation. Parent spot-checks confirmed the exact bytes, source call sequence and sample construction.

| Candidate / boundary | Assessment and discriminating evidence |
| --- | --- |
| E11 lifetime RSS resource branch | Leading supported mechanism. `_native` checks every 2,048 traversal ticks (`suite:133–146`); the profiler separately checks every 2,048 events (`:185–204`). No historical ticks/calls/RSS-at-check were saved. **Exact 2,048, pre-write crossing and first-call limb remain unverified.** Wall time shares `e11_evidence_budget`, so the reason alone would not distinguish RSS from deadline. |
| Entry profile/thread/native/depth/lock rejection | Open but clean preflight weakens many entry-state explanations. Writer independently checks these at `suite:164–184`. Preflight `frame_count=1` counts threads, not stack frames (`m1_b1_e11_preflight.py:69`). It omits RSS, metadata traversal, true entry depth, dynamic origin and scanner/write predicates. Nine saved outer frames do not prove exact E11 entry depth. |
| Profile origin or forbidden call | Open conditional alternative (`suite:185–204`). `unexpected_calls` and call-time state were not persisted. A default-clean preflight cannot certify the whole guarded operation. |
| Native drift/state change after preflight | Low-support alternatives; preflight native_matches=true is entry-time evidence, not a call-time/restore identity observation. `suite:178–179`, `:227–230` recheck the native closure. |
| Parser/record assembly | Disfavored by exact-byte write-free parse; startup and connection data fit the expected record. No historical call-time traceback exists, so mutation/state alternatives are not eliminated absolutely. |
| Secret scanner / encoded-file preparation | Open within the pre-write window. `common.py:217–222` scans, canonicalizes and calls the private writer; `:186–190` rescans bytes before `os.open(O_EXCL)`. `common.py:149–153` converts **any Exception inside the journal scanner** to `SecretDetected('journal_secret') from None`, potentially masking a guard error again. `__context__` would still matter. A generic OSError/MemoryError outside such conversion would not by itself match the outer ContractError mask. |
| Post-write budget/validator failure | Does not fit absent observation without an additional, unobserved removal mechanism. Post-write checks are `suite:213`, `:250`; validator is `:496`. |
| Copy-order contamination or B1 current-RSS abort | Strongly disfavored / excluded as the direct recorded cause, respectively. The first E11 writer precedes copy-order controls (`m1_b1_a4_source_controls.py:54–60`); entry is clean. The terminal reason is not a B1 RSS guard reason and near-A4 current RSS is below 4 GiB. |

**Bootstrap-specific correction:** the first Oracle lane's claim that only the reference audit hook exists is rejected. `m1_b1_outer.py:267–290` installs persistent `PinnedImports.find_spec` and `deny_business`; `:304` only resets `finder.importing`, removing neither. The exact bootstrap is also embedded in original `L/run-01/owner/command-result.json:1`. An uncached import inside E11 could invoke `<string>` finder code and fail the origin allowlist (`suite:196–198`). The obvious scanner imports do not establish this: journal is imported before E11 (`suite:32`, `common:149`), and dataclasses is already imported and custom metadata is rejected before scanning.

A tiny isolated CPython 3.12.11, in-memory profile/audit experiment (no project modules/writers) observed zero profile calls for a default audit hook, two with `__cantrace__=True`, and a visible `find_spec` call for an uncached missing-module lookup. Bootstrap does not set `__cantrace__`. Therefore lifecycle `sys.audit` alone must **not** be called a proven origin-guard failure. The retained finder is a real conditional difference between bootstrap and fresh-process tests, not an established r18f trigger.

No full-writer event-count or inflated-RSS reproduction was run. The parser check narrowed a useful alternative; further event counting would not recover the historical trigger. A future intrusive control, if separately authorized, should use a new private directory and the approved full bootstrap/closure, retain the complete sanitized chained exception, checkpoint, actual `ru_maxrss`, current RSS, wall elapsed/deadline, `_LAST_OBSERVATION`, file-existence boundary and input hash. A low-peak control and separately bounded high-peak arm would test sufficiency; neither may rewrite or reuse consumed r18f. An earlier competing error does not refute the latent RSS incompatibility.

### 4. Two-lane claim reconciliation

The following inventory merges duplicate material claims and keeps single-lane assertions visible. Disposition concerns the stated claim, not model authority.

| Material claim | Lane(s) | Disposition | Checked evidence / limit |
| --- | --- | --- | --- |
| First positive sample label masks the underlying ContractError; resource subclasses are included | 1, 2 | accepted | `contracts:959–983`, `common:24–33`, original result/frame record |
| Missing observation localizes before publication and before validator/PG | 1, 2 | accepted | `suite:480–496`; exact two-file sample; fixture=false |
| 2 GiB lifetime E11 versus 4 GiB sampled B1 mismatch; amendments did not update E11 | 1, 2 | accepted | Constants/checks/amendment scope in §2 |
| Original historical trigger is RSS | 1, 2 (as hypothesis) | unresolved | Strong sampled-peak support; no original exception or measured ru_maxrss-at-check |
| H1 is the only mechanism explaining all observations | 1 | rejected | Other pre-write ContractError paths and full-bootstrap differences remain possible |
| High lifetime peak prevents an otherwise successful E11 return, even if periodic checks are missed | 1 | accepted | Unconditional `suite:213`, `:250`; not proof of first error or absent-file boundary |
| First trip is exactly guard_calls=2048 in local visit, before journal scanning | 1 | unresolved | No saved counter or complete bootstrap-conditioned event trace; not repeated as fact |
| Resource-to-ContractError masking explains exit 1 rather than 2 | 1 | accepted | Direct exit mapping now checked at `test_b1_contracts.py:95–101` |
| Preflight does not close RSS/audit/origin/depth/call-time drift alternatives | 1, 2 | accepted | Preflight/writer checks compared in §3 |
| Parser deterministic on identical bytes; isolated pass weakens parser theory | 1, 2 | accepted | Safe AST parser examination; does not exclude mutable-state differences |
| Other entry/native/scanner/origin/state hypotheses remain open | 1, 2 | accepted | Boundary map and missing historical chain |
| Only the reference audit hook exists / it alone settles audit hypothesis | 1 | rejected | Actual bootstrap finder/hook plus profile-semantics distinction in §3 |
| Inflated reproduction failure with another limb eliminates H1 | 1 | rejected | Earlier failure can preempt a sufficient later RSS check; must identify checkpoint/metric |
| Reproduction can prove mechanism, not directly observe the absent historical exception | 1, 2 | accepted | Original artifacts lack chain; future reproduction is counterfactual evidence |
| Full reproduction/large allocation should be executed now | 1 (proposal) | rejected | Current task forbids evidence writes and multi-GiB allocation; not executed |
| Fresh-process tests omit prior worker peak; changing order alone does not remove peak budget | 1, 2 | accepted | Same-worker topology and lifetime metric; separate order change already failed to cure symptom |
| Repair needs new source/qualification/package, not an in-lane retry | 1, 2 | accepted | Frozen boundaries and consumed run; obligations in §7 |
| Combined old FULL1 requirement is 16,436,834,304 B, not just 13 GiB | 1, 2 | accepted | Admission arithmetic; future reserve must be recalculated |
| Historical cache/free-space/old-directory figures are current reclaim estimates | 1, 2 (both cautioned) | rejected | Replaced by fresh §5 measurements; Chrome inventory not repeated |
| Archives, consumed evidence, pinned Cargo/venv/source must stay; build subtrees are not independently disposable | 1, 2 | accepted | Policy, exact pin chains and current evidence locations in §6 |
| Named old batches may be packed only after verification/dependency/owner checks | 1, 2 | accepted | 11-11 policy and 11-14 plan conditions; no eligibility approval granted here |
| 11-14 authorization was definitely revoked by 11-17 NO-GO | 1, 2 (both raised ambiguity) | unresolved | Different scopes, no explicit revocation identified; conservative resolution in §6 |
| S2's ~85% net reclaim predicts current candidates or r18f yield | 1 | unresolved | Historical precedent only; no compression trial, APFS sharing or actual pack yield measured |
| Old r5-preparation was already packed and yields no expanded reclaim | 1 | unresolved | Not used as a fresh candidate claim; receipt/current exact-set validation not repeated for that batch |
| Extra future storage or topology changes can reuse the old reserve/prefix automatically | neither endorsed | rejected | Changed identities, reserve and affected qualification require fresh review |

### 5. Fresh disk inventory and candidate table

Inventory time **2026-11-18 15:13:15–15:13:52 UTC (23:13 +08:00)**, unless noted. Method: recursive `lstat`, no symlink following; apparent sum includes file, directory and symlink `st_size`, allocated sum is `st_blocks × 512`; no scan errors. The table is hierarchical and **must not be summed across parent/child rows**. Apparent/allocated bytes are not unique physical APFS bytes: clones/shared blocks, snapshots, hardlinks, open files and concurrent writes make actual reclaim uncertain. This was not an archive-content verification or live-writer certification.

| Exact path | Apparent B | Allocated B | Eligibility / dependency / reclaim limit |
| --- | ---: | ---: | --- |
| `ROOT` (15:16:51–15:17:11 UTC) | 78,135,793,986 | 79,726,678,016 | Inventory only; no blanket operation |
| `ROOT/prompt-exports` | 68,451,722,072 | 70,034,706,432 | Mixed evidence; no blanket deletion |
| `ROOT/prompt-exports-archives` | 9,387,499,655 | 9,390,927,872 | Preserve archive generations, manifests, receipts, restores |
| `ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01` | 37,010,873,720 | 37,870,694,400 | Preserve current campaign and transitive pins |
| `R` | 36,465,779,986 | 37,067,726,848 | Sealed revision/provenance store; no broad pruning or pack approval |
| `L` | 4,587,747,806 | 4,658,556,928 | Preserve consumed r18f expanded evidence/package |
| `L/run-01` | 4,585,550,614 | 4,656,295,936 | Preserve; no build-cache carve-out |
| `ROOT/prompt-exports/v25-m1-recovery-r5-current-entry-preparation-20261113-01` | 4,468,923,925 | 4,544,274,432 | Verified-pack-only candidate at most; not explicitly named in the 11-14 list; pin/idle eligibility unproved |
| `ROOT/prompt-exports/v25-m1-b1-validation-preparation-20261113-01` | 2,755,454,270 | 2,820,677,632 | **Preserve pending dependency disposition**; inverse/prior expected-byte references remain (§6) |
| `ROOT/prompt-exports/v25-m1-recovery-r5-current744-preparation-20261113-02` | 2,735,838,854 | 2,801,917,952 | Named conditional pack candidate; no proof all tools/recipes have detached or all owners are idle |
| `ROOT/prompt-exports/v25-m1-b1-wp1-dp2-20261114-01` | 2,930,189,819 | 3,056,578,560 | Preserved provenance/pins; not disposable cache |
| `ROOT/prompt-exports/v25-m1-p0-repair-20261109-final` | 2,816,854,200 | 2,818,949,120 | Preserve: current declaration contains archive/restore/expanded-record chain |
| `ROOT/prompt-exports/v25-m1-a4-full-archive-resume-20261111-04` | 2,481,476,663 | 2,552,668,160 | Accepted historical evidence; no deletion eligibility established |
| `ROOT/prompt-exports/v25-m1-all284-diagnostic-20261113-01` | 2,220,928,347 | 2,265,206,784 | Historical diagnostic evidence; only future verified-pack consideration |
| `ROOT/prompt-exports/v25-m1-a3-coordinator-20261110-01` | 2,021,428,258 | 2,052,612,096 | Preserve: holds approved prepared Cargo home |
| `ROOT/prompt-exports/intermediate-archives-20261113-01` | 573,680,489 | 573,685,760 | Preserve archive/provenance; no presumed coverage of other trees |
| `ROOT/prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home` (15:16:51–15:17:11 UTC) | 289,612,232 | 312,639,488 | Preserve pinned 125-package/7,997-file input |
| `B/cargo-home` (15:14:50 UTC) | 289,612,232 | 312,639,488 | Regenerable in principle, but retained run evidence: do not delete piecemeal |
| `/Users/wxl/Projects/pg-agent/.venv` (15:16:51–15:17:11 UTC) | 507,367,059 | 545,255,424 | Preserve approved Python closure; tool dependency, not cleanup target |
| `ROOT/.venv` | 35,871 | 77,824 | Preserve environment links/configuration; distinct from approved main venv |
| `ROOT/.cache` | 4,488 | 16,384 | uv locks/tags/two interpreter msgpack records: regenerable class, negligible; no deletion authorized |
| `ROOT/v25/rust` | 473,170 | 536,576 | Source; preserve |
| `ROOT/.pgdata`; `ROOT/v25/rust/target`; `ROOT/prompt-exports/v25-m1-b2-process-api-probe-20261111-02/target` | absent | absent | No current reclaim; do not reuse historical B2 target size |

The three old preparation rows total **10,166,870,016 allocated B**. There are **zero matching `<batch-name>.*` archive generations** in the archive root for those three names. No complete current coverage by an intermediate archive was established. They therefore cannot be called “already safely archived duplicates.” Neither absence of live owner/writer/PG nor absence of every transitive pin was proved for them. The validation-preparation row has positive dependency evidence, not just an absence-of-proof caveat.

The archive subset was measured separately at **15:15:06 UTC**: 301 `.tar.zst` files, **8,996,251,993 apparent B / 8,996,954,112 allocated B**. Preserve these sole-copy candidates; archive-root totals above also include manifests/receipts and management artifacts. Root mtimes are not latest descendant-write times and are not used to infer inactivity.

Actual r18f Rust outputs are under `B/work`, not root `v25/rust/target`:

| Exact path | Apparent B | Allocated B |
| --- | ---: | ---: |
| `B/work/checks-target` | 378,514,926 | 383,889,408 |
| `B/work/required-mutant-target` | 264,054,571 | 266,674,176 |
| `B/work/mutant-pgnum_as_helper-target` | 263,789,540 | 266,403,840 |
| `B/work/mutant-schema_sort-target` | 264,277,371 | 266,887,168 |
| `B/work/mutant-strictJ_global-target` | 263,705,760 | 266,326,016 |
| `B/work/candidate-target` | 259,912,492 | 262,537,216 |

Measured from 15:14:50 UTC; total allocated **1,712,717,824 B**. All six stay with consumed run evidence; “rebuildable” does not mean removal preserves the run's exact set or receipts.

Fresh `statvfs` at **2026-11-18 15:16:51.327849 UTC**: available **12,184,977,408 B**, filesystem total **245,107,195,904 B**, device **16777231**, fragment size **4,096 B**. Against the existing FULL1 arithmetic, **16,436,834,304 − 12,184,977,408 = 4,251,856,896 B deficit**. This is 323,866,624 B worse than the report's earlier 22:42 sample, illustrating drift. No material direct-delete candidate was proved safe. Even the previously measured Chrome total, if hypothetically fully reclaimed without refill/shared/open-file effects, would leave only 454,414,336 B beyond that requirement; this is arithmetic on stale cache figures, not a new measurement or authorization. A future revision must recompute its own `R_unmaterialized` and sample actual free space at admission.

### 6. Exact pin evidence and conservative archive-policy applicability

`Q/EXTERNAL-R18F-DECLARATION.json:1`, `$.packages[0..7]`, binds eight chains via `.archive.path`, `.manifest.path`, `.receipt.path`, `.restore.path` and `.records`. All archive paths are under `ROOT/prompt-exports-archives/`. For each exact name below, the chain is `<name>.g0001.tar.zst`, `<name>.g0001.manifest.jsonl`, `<name>.g0001.receipt.json`, and `<name>.restore-<suffix>.json`:

| Index | Exact name | Restore suffix |
| ---: | --- | --- |
| 0 | `v25-m1-b1-prep-20261110-01` | `1794382094073822000` |
| 1 | `v25-m1-b1-source-draft-20261110-01` | `1794382094205412000` |
| 2 | `v25-m1-b1-source-draft-20261110-02` | `1794382094336910000` |
| 3 | `v25-m1-b1-source-draft-20261110-03` | `1794381988468591000` |
| 4 | `v25-m1-b1-a4-rebase-prep-20261110-01` | `1794381988528344000` |
| 5 | `v25-m1-b1-caller-profiles-20261110-01` | `1794381988582955000` |
| 6 | `v25-m1-b1-leaf-oracles-20261110-01` | `1794381989044699000` |
| 7 | `v25-m1-p0-repair-20261109-final` | `1794376604611650000` |

`Q/PREPARED-CACHE-RECHECK.json:1`, `$.record.home`, names the exact A3 Cargo home in §5; `Q/FORMAL-B1INPUTS-CAPTURE-R18F.json:1`, `$.external.files[36].path` onward records those inputs. The approved venv/CPython closure is bound by `Q/PYTHON-CLOSURE-R18F.json:1` and original owner bootstrap argv. Preserve archive originals, expanded identities and restore maps unless a separately reviewed storage transition rebinds them.

Validation-preparation dependency evidence was spot-checked directly: `R/r5-static-v3/lanes/full1/ROOT-CANDIDATE-RELEASE.json:1` fields `run_a4_inverse_expected_bytes.path` and `run_prior_expected_bytes.path` point to its `references/R4-A4-EXPECTED-INVERSE-v2.txt` and `references/W2AB-run_prior.txt`. Its `recipes/SOURCE-FINALIZATION.json` and `released/R4-REBIND-RECEIPT.json` also remain in the scoped dependency findings. Current `L/STATIC-READ-PINS.json:1` directly preserves r5-static-v3 material at `.pins[1,2,7,8,9,11,12,13,14,45,48]`, including `QUALIFICATION-DOMAINS.json`, `FINAL-WP1A-BINDINGS.json`, `STATIC-SHARED-INPUTS.json`, `AUDIT-TOOLS-MANIFEST-v7.json` and reserve files. This does not prove that every historical referenced file will be executed again, but it rules out assuming the old qualification graph is irrelevant. A path-by-path transitive disposition is required before packing.

Policy reconciliation is conservative, without inventing a revocation:

- `docs/reviews/v25-prompt-exports-archive-policy-2026-11-11.md:3`, `:26–37` authorizes verified content-preserving packing after users/writers finish, preserves generations, and forbids packing monitored evidence. This is not direct-deletion authority for sole copies.
- `docs/plans/v25-m1-b1-3gib-closeout-execution-plan-2026-11-14.md:73–77` conditionally names old batches, requires dependencies detached and no active owner/writer/PG, explicitly retains referenced validation-preparation, and keeps FULL1 expanded through FULL2's independent audit.
- `docs/reviews/v25-m1-b1-r17h-space-reclaim-2026-11-17.md:3–5`, `:41–76` is a bounded cache-reclaim report. Its NO-GO/material-policy language does not explicitly rescind the earlier verified-pack authorization; its destructive retirement options must not be conflated with verified packing. Conversely, it is not a new authorization to pack current revisions or consumed r18 evidence.
- Therefore current investigation authority remains read-only. Named old batches are **conditional verified-pack candidates**, not approved actions. Current live pins fail or leave unresolved the necessary eligibility predicates; r18f and consumed r18c/r18d/r18e evidence stay protected. If a later root action relies on the historical grant, it must name the exact top-level batch, show that the grant's conditions still hold, settle any remaining scope ambiguity, and rebind changed storage identities. Do not elevate this inventory into permission to prune.

`prompt-exports-archives/manage_archives.py:96–140` creates a fresh generation, verifies the compressed stream and source exact set/metadata, writes verified evidence, then removes expanded source and writes its receipt. `:148–195` restores with identity mapping and `source_allocated_bytes + 512 MiB` headroom; the utility itself is not a live-owner/PG checker. Archive presence alone is insufficient. Historical S2 compression yield is not a guaranteed estimate for these candidates; no compression, hardlink/clone exclusivity analysis or reclaim trial was performed. Guaranteed material reclaim established by this investigation: **none**.

### 7. Actionable repair locations and qualification obligations — no implementation

1. **Resource-contract decision:** `m1_a4_suite.py:36`, `:46`, `:137`, `:204`, `:213`, `:250` are the concrete E11 budget declaration/enforcement sites. Merely increasing B1's sampled constant again does not fix their lifetime scope. Options requiring an explicit reviewed amendment are an appropriate whole-worker peak budget for E11, a different precisely defined writer resource metric, or process isolation. A delta of two lifetime peaks is not current writer memory and must not be presented as such. Separate-process A4 changes topology; keeping the entire worker below 2 GiB changes memory requirements. None is authorized here.
2. **Diagnostic preservation:** `m1_a4_contracts.py:964–966`, `common.py:149–153`, `test_b1_contracts.py:95–101`, and `m1_a4_suite.py:252` are the masking/telemetry boundaries. A future design should retain sanitized original type/reason/cause/context and identify the exact check and measured metric without logging sensitive values, bypassing scanners, or trying to write through a poisoned store. Merely retaining terminal error type cannot distinguish wall/RSS or nested scanner masking.
3. **Full-bootstrap qualification:** include the actual persistent finder/audit configuration (`m1_b1_outer.py:267–304`) and prior-worker memory history in affected qualification. Fresh-process parser/writer controls alone do not exercise this boundary. Preserve origin restrictions, fixed evidence names, native shape checks, scan of structured and encoded data, O_EXCL, poisoning, restoration/fatal behavior, and the validator outside the elevated-resource window; existing E11 controls are at `m1_a4_contracts.py:1038–1109`.
4. **Frozen/source obligations:** the existing plan freezes regression/suite/phase-facts and three function bodies, disallows casual writer instrumentation and requires reporting frozen conflicts (`closeout-execution-plan:34–36`, `:65`). Any proposed E11/topology/diagnostic change needs a named disposition of those boundaries, new aggregate and affected source/closure/profile pins, seven-domain dependency-specific requalification and independent/root review. Preserve the current 752 source and regression identity as historical input. Do not alter them in place as part of this investigation.
5. **Next-run obligations:** no retry of consumed r18f. A changed candidate needs newly accepted qualification/release and any fresh prefix required by invalidation rules, new sealed lane/package, fresh reserve accounting and actual admission, then original full acceptance obligations. Neither this investigation nor a successful diagnostic awards B1 or M1 acceptance. Space work must protect retained evidence and current dependencies first; no claim that reclaim alone makes the next attempt safe or admissible.

### 8. Additional Oracle selection / direct-read inputs for root

Keep both original lanes and this completed findings section. Add or expand the following beyond the original 33-file selection:

- `v25/tests/test_b1_contracts.py:95–113` — actual terminal exception recording and exit-code mapping.
- `v25/harness/m1_b1_outer.py:267–304`, `:365`, `:429` — full bootstrap finder/audit lifetime and `<string>` origin, not only the already selected guardian RSS slices.
- `v25/harness/m1_a4_contracts.py:1038–1109` — E11 qualification obligations, in addition to the original witness-control slice.
- Direct-read original gitignored evidence: `B/failure-context.json:1`, `B/result.json:1`, `B/a4-e11-entry-before-source-controls.json:1`, `B/b1-phase-facts/a4-begin.json:1`; both sample files; `L/run-01/{owner/command.stdout,owner/command.stderr,guardian/worker.stdout,guardian/worker.stderr}`. Include only relevant bootstrap/terminal excerpts, not entire embedded argv dumps.
- Heartbeat exemplars `L/run-01/guardian/heartbeats/{004552,004559,004742,004743,004751}.json:1` plus this all-4,752 reconstruction. These samples are not a substitute for the complete-series computation.
- `Q/EXTERNAL-R18F-DECLARATION.json:1` (eight package chains and records), `Q/PREPARED-CACHE-RECHECK.json:1`, `Q/FORMAL-B1INPUTS-CAPTURE-R18F.json:1`, `Q/PYTHON-CLOSURE-R18F.json:1`, `L/STATIC-READ-PINS.json:1`.
- `R/r5-static-v3/lanes/full1/ROOT-CANDIDATE-RELEASE.json:1`, `R/r5-static-v3/QUALIFICATION-DOMAINS.json:1`, and `ROOT/prompt-exports/v25-m1-b1-validation-preparation-20261113-01/{recipes/SOURCE-FINALIZATION.json,released/R4-REBIND-RECEIPT.json,references/R4-A4-EXPECTED-INVERSE-v2.txt,references/W2AB-run_prior.txt}` for candidate dependency adjudication.

Gitignored evidence may be unavailable to the workspace selector; root should explicitly supply bounded verified excerpts/direct reads, preserving the originals. No further broad probe is needed to interpret these findings; exact historical trigger and exact 2,048-event timing remain unresolved by the retained evidence.


## Investigation Log

### Phase 1 — Triage

**Hypothesis:** The apparent SQL-witness error is a masked harness/control failure; hosting is not the cause of this run's exit.

**Findings:** Terminal review, new clean-entry evidence and frozen source identity already establish the narrow failure boundary, but not its root cause. The full run is consumed and cannot be retried in place.

**Evidence:** Primary reports and exact lane evidence listed above.

**Conclusion:** Proceed with external host-cache inventory, required context_builder, one pair investigator with narrow delegated workspace probes, then curated Oracle synthesis. No cleanup or source repair is authorized by this read-only workflow.

### Phase 2 — Context Builder and two-lane initial assessment

Context Builder completed and selected 33 relevant files (26 full files, seven slices). Both initial Oracle lanes completed: `claude-opus-5-5` and `gpt-6-astra-fast-xhigh`, group `5F7A4410-DC16-4971-A806-20EB6AEFAE23`. Durable export: `prompt-exports/oracle-question-2026-11-18-230656-r18f-full1-0fa7e4-05a4.md`.

Both lanes identify the E11 lifetime-peak RSS versus B1 sampled-current RSS mismatch as the leading hypothesis, while distinguishing it from direct observation of the historical exception. The first lane's exact `guard_calls == 2048` prediction is not established evidence. The second lane's description of a historical archival-policy conflict also requires scope verification; neither claim is accepted by model agreement alone. All suggested new multi-GiB/scratch reproductions remain unexecuted in this read-only investigation.

### Phase 3 — Pair investigation

Pair session `2EE8072A-4026-4DEB-9B1D-B1DF043B6BD9` and all three probes completed. Findings are above. Coordinator spot-checked the budget code, masked failure-context, terminal emitter, persistent bootstrap finder, heartbeat 004552, r5 expected-byte references and 11 current r5 pins. An independent candidate-size check reproduced current744 apparent=2,735,838,854 B and allocated=2,801,917,952 B. The regression digest remains frozen.

### Phase 4 — Refocused Oracle synthesis and reconciliation

**Oracle reconciliation:** both follow-up lanes completed; none failed or remained pending. The selection was refreshed to 34 files, retaining the original context and adding the actual exception emitter, full-bootstrap slices and E11 controls. Export: `prompt-exports/oracle-chat-2026-11-18-232651-r18f-full1-0fa7e4-b14d.md`. Both full responses were read through the end marker. The earlier material-claim inventory remains in Investigator Findings §4; follow-up corrections/disagreements are adjudicated below.

| Follow-up material claim | Lane(s) | Disposition | Evidence / resolution |
| --- | --- | --- | --- |
| Budget-scope incompatibility and exception masking are confirmed; historical initiating exception is not | 1, 2 | accepted | Direct code, saved replacement frames, heartbeat evidence; no original chain/ru_maxrss-at-check |
| RSS is the only mechanism fitting the absent-observation boundary | 1 | rejected | Entry/origin/scanner ContractError paths still fit; sufficiency for eventual failure does not identify the first check |
| Parser and complete assembly are eliminated by AST examination | 1 | rejected | Safe exact-byte examination strongly weakens this theory but is not original-worker execution or complete state-equivalence proof; lane 2's weaker wording is accepted |
| The 180-second deadline caused this roughly eight-second A4 failure | 1 excludes; 2 retains need for checkpoint | unresolved | Timing strongly disfavors ordinary wall exhaustion; exact writer checkpoint/clock reading was not retained. Do not infer the metric from shared reason text |
| Restoration-detected native drift/restore-fatal independently explains normal FAIL/exit 1 | 1, 2 exclude | rejected | `suite:234–249` fatal path writes stderr and exits 74, unlike the saved ordinary result; entry native mismatch remains separate |
| B1 RSS abort, this invocation's later copy-order control, PG and SQL validator are immediate causes | 1, 2 exclude | rejected | Terminal reason, source order, fixture=false and missing first observation |
| Exact 2048 event count/zero guard calls identifies the trigger | 1 withdraws, 2 cautions | unresolved | `_native` can fail before installing profiler; no counter retained. Zero calls alone does not identify entry-state rejection |
| Exit 1 favors RSS over other underlying ContractError subclasses | 1 withdraws, 2 explains mask | rejected | Wrapper erases class/reason; emitter classifies replacement only |
| Persistent finder exists; default audit hook itself proves forbidden origin | 1, 2 distinguish | accepted | Finder/hook existence and distinction accepted, not a proven failure. Uncached finder calls remain conditional |
| Correct sample/peak figures: 12 transactions; 2,846,496 KiB = 2,914,811,904 B (~2.715 GiB) | 1, 2 | accepted | Exact sample construction and original heartbeat; use byte values throughout |
| Growth between lifetime-peak baselines measures writer memory | 1 proposes baseline option; 2 rejects peak subtraction | rejected | High-water mark subtraction misses growth below an earlier peak. Any alternative metric needs an explicit new contract |
| B1-local sanitized chain/preflight telemetry may avoid changing frozen regression | 1; 2 broader diagnostic advice | accepted | Useful design lead, not exemption from source/pin/qualification changes. Cover suppressed context, poisoned-store handling, actual checkpoint and metric |
| A single generic launch flag string or low-memory fresh process is sufficient qualification | 1 names flags; 2 insists approved closure | rejected | Use the exact approved layered bootstrap and its runtime checks; preserve its persistent finder/audit state and memory-history conditions |
| Current744 packing yields ~2.37 GB and Chrome plus packing ~7.08 GB | 1 | unresolved | No compression/exclusive-block measurement or eligibility certification; omit forecast from actionable reclaim total |
| r18f run is the largest single cause of the free-space deficit | 1 | unresolved | Its allocated size is measured, but causal filesystem accounting was not performed; no justification to prune it |
| Chrome margin is small; preparation trees are conditional; no material guaranteed reclaim; 11-17 is not explicit revocation | 1, 2 | accepted | Fresh inventory, positive pin checks, scope-specific policy reads; no cleanup authorization inferred |
| Ordinary du deduplicates hardlinks, per-path lstat sum does not; neither equals exclusive APFS reclaim | 1, 2 | accepted | Report inventory uses lstat; future before/after free-space measurement still needs allowance for concurrent writes/snapshots |
| Pack writes verified record before removal and receipt afterward; S2 arithmetic omits new metadata overhead | 2 | accepted | Coordinator read `manage_archives.py:96–140`; no pack executed |

No second investigation or re-review was needed. Disagreements are retained explicitly rather than resolved by model voting.

## Root Cause

**Confirmed integration defect:** E11 declares `RSS=2*1024**3` and tests `resource.getrusage(resource.RUSAGE_SELF).ru_maxrss` at `v25/harness/m1_a4_suite.py:46`, `:137`, `:204`, `:213`, `:250`. B1's 4 GiB sampled-current limit is at `m1_b1_process.py:18`, consumed by the guardian at `m1_b1_outer.py:764`. A4 executes after prior phases in that same worker (`m1_b1_suite.py:426`). A prior peak is not reset by freeing memory. If the worker's actual lifetime peak is already above 2 GiB, an otherwise successful E11 call cannot return success, even if its present footprint is small. The earlier resource amendments left this interaction unresolved.

**Confirmed diagnostic defect:** `m1_a4_contracts.py:964` catches the underlying ContractError subclass and replaces it with the positive-sample label. `test_b1_contracts.py:95` saves only that replacement's traceback. The original exception chain and writer observation remain absent from durable evidence. Consequently, `parameters-lf-True` is a sample identifier, not a root-cause code.

**Historical r18f attribution:** lifetime RSS is the leading, strongly supported explanation: the same worker had a sampled 2,914,811,904 B peak before A4, followed by a low-current-RSS first-writer failure. It is not a directly observed RSS rejection. No actual ru_maxrss-at-check, failing checkpoint or counter was retained, and no full-bootstrap writer reproduction was performed. The absent observation requires a pre-publication failure; unconditional post-write RSS checks alone do not prove that boundary. Exact `guard_calls == 2048` is not established.

**Excluded or weakened alternatives:** hosting interruption, B1 sampled-RSS abort, real PG and the downstream SQL validator do not explain this terminal result. This invocation's later copy-order control was not reached. Exact-input parsing succeeds in the bounded write-free examination, strongly weakening malformed-input/parser logic. Call-time E11 state/origin/scanner failures remain alternatives; the persistent bootstrap finder must be included in future qualification. Restore-fatal behavior does not match the normal exit-1 result.

The read-only investigation has exhausted the retained evidence needed for this attribution. Recovering an exact initiating cause now requires a new diagnostic execution; rereading the consumed run cannot recover discarded process state.

## Recommendations

1. **Make the next step a bounded diagnostic/repair design, not another FULL1.** Use the exact approved bootstrap/closure and a new private scratch. Compare low-peak and bounded high-peak arms, preserving sanitized exception chains (including suppressed context), the failing check, actual ru_maxrss/current RSS, deadline and writer counters. Establish whether the failure precedes observation publication. This is proposed successor work, not an execution performed or authorized by this read-only investigation.
2. **Resolve the E11 resource contract explicitly.** The smallest code-change candidate is a reviewed whole-worker peak budget compatible with B1; it changes A4's currently frozen resource semantics and must not be silently adopted. A precisely defined current/writer metric or fresh-process topology is an alternative with broader validation impact. Raising only B1's constant or subtracting lifetime peaks is not a solution. Concrete enforcement sites are listed above.
3. **Preserve diagnostic evidence without weakening guards.** Design changes around `m1_b1_e11_preflight.py`, the B1-local call in `m1_b1_a4_source_controls.py:56`, and `test_b1_contracts.py:95` may preserve information without editing `m1_b1_regression.py`; they still need new source identity/pins and affected qualification. Do not write through a poisoned store or bypass secret scanning/origin restrictions. Review exception masking at `m1_a4_contracts.py:964` and `common.py:149` as part of that design.
4. **Use the disk table as a decision list, not a deletion list.** Re-measure Chrome caches and actual free space first. The earlier ~4.38 GiB cache total gives only ~0.42 GiB nominal margin against the latest old-requirement deficit, and refill was observed. Next consider the specifically named current744 whole-batch pack candidate (2,801,917,952 allocated B), only after proving detached dependencies and no active owner/writer/PG. The 4,544,274,432 B current-entry tree needs its own scope/dependency decision; validation-preparation stays until its positive references are resolved. Use verified fresh-generation packing, never subtree rm. No compression ratio or reclaim amount is guaranteed here.
5. **Preserve acceptance history and recertify the successor.** Keep consumed r18c/r18d/r18e/r18f evidence, archive generations/receipts/maps, approved Cargo/Python/Rust inputs, and the frozen regression bytes. Any accepted repair needs explicit frozen-boundary disposition, new aggregate and closure/profile pins, affected qualification and independent review, a fresh sealed lane, recomputed reserve and current admission checks. No in-place retry; no B1/M1 acceptance, staging, commit or push follows from this report.

## Preventive Measures

- Define each budget's scope (whole worker, process group, current RSS, lifetime peak) in a shared acceptance matrix; compare nested limits before qualification.
- Exercise evidence writing after realistic prior-phase memory history under the exact bootstrap, while retaining all existing E11 rejection/restoration tests.
- Record sanitized cause/context and resource checkpoint telemetry before a wrapper reduces errors to a sample label; distinguish RSS, elapsed time, file size and origin failures.
- Track top-level evidence owners and transitive storage pins alongside archive eligibility. Treat build outputs inside sealed evidence as part of its exact set.
- Measure actual free space at launch; stale cache sizes and compression ratios are planning inputs, not admission evidence. Preserve the original 13 GiB plus outstanding-reserve requirement and runtime guards.

Investigation closeout: all delegated work completed; only this report was edited. No source repair, qualification, cleanup, packing, new lane or milestone completion is claimed.
