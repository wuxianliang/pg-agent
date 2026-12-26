# Investigation: r17j full1 guardian process-identity failure (2026-11-17)

## Summary

The r17j full1 launch did not fail in the candidate. All `278/278` nested terminal
checks are valid (`271` exit `0`, `7` expected negative controls). The launch failed
in the independent guardian's periodic `tick()`: a short-lived A4 repair-control child
(spawned with `start_new_session=True` by `DuplexDriver`) was visible in the `ps`
snapshot but had already exited when `process_identity()` queried it; the strict
require treats that transient terminal state as a contract error
(`b1_guardian_process_identity`). The exact failed PID and native return were not
recorded. The strongest timing candidate is `99850` (`R09-local-callback-sleep`);
`99842` was already registered at heartbeat `004657` and is excluded. The validator's
line-187 classified-exit assertion then failed; its line-188
`outer['error'] is None` assertion was not reached, and the owner reported
`PG_owner: NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`.

This is a harness/guardian race, not evidence that the B1 candidate is wrong. It is
still a real failure: the attempt is consumed, B1 is not accepted, and FULL2 remains
locked until a new reviewed revision fixes the discovery path.

## Symptoms

- `guardian.tick` `ContractError` reason `b1_guardian_process_identity`
  (`v25/harness/m1_b1_outer.py:521`).
- Guardian `outer-result.json`: `exit: -15` (worker killed by cleanup),
  `classified_exit: 1`, `business_pass: false`, `nested_terminal.failed: false`,
  `fixture_runtime: null`.
- Validator `original_outer_terminal_failed` `AssertionError`
  (`ROOT-OWNED-VALIDATION.py:187`, classified-exit equality); the following
  `actual_exit_failed` assertion (`:188`, `outer['error'] is None`) is not reached.
  The owner then labels `PG_owner: NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`.
- `abort-before-cleanup.json` group set is **set-equal** to heartbeat `004657`
  (282 groups): the failing tick did not register a new group.
- Last successful heartbeat `004657` at `22:13:54`; it registers observed group
  `99842` (leader `99842`, ppid `64059` = worker) with `preexec_admitted: false`.
  `99842` is therefore context, not the failing discovery target.
- `batch/repair-controls/` shows five sequential `R09-*` children. `99842` is
  `R09-seed_claim`; the last is `99850` (`R09-local-callback-sleep`), launched at
  monotonic `8738667127583`, duration `0.3074 s`, so its death overlaps tick `4658`.
  Its receipt has `killpg0` EPERM and a matching `<defunct>` member, like the
  earlier siblings. The other two saved observed groups (`95369`, `98215`) are A2
  helpers (`m1_a2_helper.py`, exit 0), not R09.

## Background / Prior Research

No external/web research was required. The run source in evidence matches the current
workspace file byte-for-byte:

- `v25/harness/m1_b1_outer.py` sha256
  `743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94` equals
  `run-01/guardian/guardian-source.py`.
- The r17j package only rebinds lane pins; no source change was introduced by r17j.
- Native probe on this host: for a child that has exited but is not yet reaped,
  `proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, ...)` returns `size == 0` with
  `errno == ESRCH`; after `wait()` it also returns `0/ESRCH`. Therefore a process
  visible in `ps` (including `<defunct>`) can already be unqueryable by the time
  `process_identity()` runs.

## Investigator Findings

### Independent verification scope and evidence names

Read-only investigation on 2026-11-17; the only repository write is this appended
section. No source edits, Git writes, acceptance harness, PG, or sealed-evidence
writes were performed. Source references below use the unchanged checkout line
numbers. Existing sections are retained; qualifications/corrections below take
precedence over their stronger causal claims.

For reproducible evidence references, define:

- `L` = `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17j-full1-release-01/lanes/full1/`.
- `G` = `L/run-01/guardian/`; `O` = `L/run-01/owner/`.
- `F` = `prompt-exports/v25-r17j-build-20261117-01/RUN-FAILURE-R17J-2026-11-17.json`.

JSON references identify keys because most evidence files occupy one serialized
line. I independently read the evidence, compared request/ack hashes and source
bytes, and scanned all 4,658 persisted heartbeats. A separate bounded native probe
used one disposable Python child, no evidence directory, `-B`, and a `finally`
reap. Its output is recorded below; it is a mechanism check, not an acceptance gate.

### 1. Exact failing call: 717 or 719, not admission, parent, or spawn

`G/abort-before-cleanup.json:error` and `G/outer-result.json:error` both contain
`category=contract`, `operation=guardian.tick`, `error_class=ContractError`,
`reason=b1_guardian_process_identity`. The unchanged native require is
`v25/harness/m1_b1_outer.py:521`.

| Candidate call | Independently checked disposition |
| --- | --- |
| `Guardian.tick():651`, parent | Excluded. Lines 652-653 wrap any exception as `MonitorFailure('guardian.parent_identity', ...)`; launch lines 814-817 would record `category=prerequisite`, operation `guardian.parent_identity`. A successful query with changed parent identity instead yields `b1_guardian_parent_drift` at line 654. Neither matches the recorded error. |
| `Guardian.tick():689`, request admission | Excluded. There are 279 requests and 279 acks, with exactly equal token sets; every ack's `request_sha256` equals the corresponding raw request hash. More decisively, **all 279 hashes already appear in heartbeat 004657's `request_sha256`**. Lines 668-669 skip those tokens on the failing tick. The lookup at 689 precedes `self.seen` and ack creation at 707-708; a failure there exits to launch cleanup, so a missing ack could not be filled by a later successful tick. Counts alone would be weaker evidence; token/hash equality plus the prior heartbeat closes that gap. |
| `Guardian.tick():717`, observed descendant; `:719`, group leader | The only matching remaining calls. Both propagate the same unannotated ContractError; neither records its failing argument/native result. Evidence cannot distinguish them. |
| `Guardian.launch():780`, initial worker identity | Excluded. Line 775 sets operation `guardian.spawn_evidence`; `guardian.tick` is assigned only at 797. `worker-spawn.json`, successful worker admission and 4,658 heartbeats also prove startup passed. |

The abort state's 282 PGIDs equal heartbeat 004657's `registered_groups` exactly.
There was no newly registered group before the failure. This is set equality,
not a claim that differently structured JSON files are byte-identical.

### 2. Process context and strongest PID bound

`G/observed-group-99842.json` records successful descendant **and** leader queries:
PID/PGID 99842, PPID 64059, UID 501, birth `[1794924834,72566]`,
`preexec_admitted=false`. `G/heartbeats/004657.json:observed_owned` includes
`[99842,64059,99842,14576]`; the same heartbeat already registers group 99842.
**99842 in that original group cannot be the failing discovery target**: line 713
explicitly excludes PGIDs already in `self.groups`, and that map is not cleared
between the heartbeat and abort. Its observed-group record is evidence of success,
not the failed lookup.

The five `G/batch/repair-controls/R09-*/launch.json` / `command.json` pairs identify:

| Control | PID = PGID | Launch monotonic ns | Duration seconds |
| --- | ---: | ---: | ---: |
| `R09-new_scope` | 99840 | 8737507982458 | 0.295412084 |
| `R09-seed_claim` | 99842 | 8737804761083 | 0.276603208 |
| `R09-commit` | 99845 | 8738078163583 | 0.278372625 |
| `R09-rollback` | 99847 | 8738357162875 | 0.302566333 |
| `R09-local-callback-sleep` | 99850 | 8738667127583 | 0.307389667 |

Each command receipt records `killpg0` errno 1 (EPERM), `leader_reaped=false`, a
single matching `<defunct>` member, then eventual `groupgone=true`, no cleanup
errors, and returncode -15. These are intentional deadline controls:
`m1_a4_contracts.py:575-614` constructs the driver and expects
`a4_audit_deadline` / `a4_driver_callback_deadline`; `m1_a4_pg.py:306-307` spawns a
new session. The R09 names do not imply a live PG connection: the control uses a
fake connection backed by `os.pipe()` (`m1_a4_contracts.py:580-601`).

`DuplexDriver._group_alive()` records EPERM and invokes `_ps_observation()` at
`m1_a4_pg.py:182-210`; `_ps_observation():212-240` uses `/bin/ps -axo
pgid=,pid=,comm=`. It has no `start_new_session=True`, so that ps helper inherits
the worker's already-known PGID and is not itself a new unknown session. These
receipts prove a transient zombie observation, **not** the failed guardian's
native errno or the absence of every member at a different instant. EPERM must
not be reinterpreted as ESRCH.

**Strongest contextual candidate: 99850, still not an exact attribution.** Last
heartbeat monotonic ns is 8738365680416. Scheduling at `m1_b1_outer.py:799` puts the
next tick at least about 0.5 seconds later, after the first four R09 drivers'
recorded completion intervals. The 99850 interval overlaps that next tick.
Abort file mtime is 22:13:55.199823294 +08:00; its R09 command receipt mtime is
22:13:55.239707118. Timing strengthens 99850 over the other siblings, but mtimes and
driver intervals cannot recover the missing failed `ps` snapshot or query
argument. The strict bound is a PID/group selected through owned ancestry with a
PGID not among the 282 registered groups; 717 versus 719 remains unknown.

**Correction to Phase 3:** all three saved observed groups are direct worker
children, but only 99842 is R09. Group 95369 is the A2 helper in
`G/batch/helper-primary/command.json`; 98215 is the A2 helper in
`G/batch/b1-a2-reference-reconstruction/helper-primary/command.json`. Both receipts
name `m1_a2_helper.py`, exit 0, and successful cleanup.

### 3. Native race verified; exact r17j native outcome not recorded

The local bounded probe observed child 13991 as `Z / <defunct>` before reap:

| Native query | Returned size / expected | Immediate errno | Status / interpretation |
| --- | --- | --- | --- |
| `proc_pidinfo(pid,3,0,...)` | 0 / 136 | 3 = ESRCH | strict `process_identity()` raised the recorded ContractError |
| `proc_pidinfo(pid,3,1,...)` | 136 / 136 | 0 | status 5, complete matching identity |
| `cleanup_process_identity()` before reap | 136 / 136 | 0 | `UNKNOWN`, identity retained, native_status 5 |
| Same cleanup query after `wait()` | 0 / 136 | 3 = ESRCH | `ABSENT`, identity null |

This independently validates the mechanism: `ps` visibility does not guarantee
strict native identity availability. It also exposes an important distinction:
`process_identity():515-523` uses argument **0**;
`cleanup_process_identity():468-477` uses argument **1**. The latter is not merely
an exception-catching wrapper. `cleanup_identity_observation():480-487` preserves
zombie identity as `UNKNOWN`; only zero bytes with immediate ESRCH is `ABSENT`.
Short reads, zero errno without a valid identity, PID mismatch and permission
errors are not absence.

The r17j strict call saved neither size, errno, PID nor status. Therefore an
exit/zombie race is strongly supported and independently reproducible, but the
report's assertion that this specific call returned `0/ESRCH` or status 5 is a
hypothesis, not a per-call recorded fact. PID mismatch/other short native failure
cannot be eliminated from that fixed error string alone.

### 4. Minimal safe fix design and the leader-terminal trap

**Recommend a discovery-only change; do not globally relax `process_identity()`.**
Keep request admission at `m1_b1_outer.py:689`, `require_outer():539`, parent
validation at 651, worker startup at 780, and `register_spawn():560` strict.

A precise conservative implementation boundary is:

1. Add a discovery helper, e.g. `Guardian.observe_owned_group(pid, row, observed)`,
   adjacent to `tick()`, and replace only the lookup/registration block at
   `m1_b1_outer.py:717-724` with it. Use `cleanup_process_identity()` for the
   descendant and leader, retaining requested PID, snapshot row, immediate errno,
   returned/expected size, native status and identity in bounded evidence. When
   `pid == row[2]`, reuse one observation instead of racing two identical calls.
   Preserve the PGID drift check at 718 and existing origin semantics.
2. A complete, matching live identity follows the existing registration path.
   A complete matching status-5 identity with zero errno is a **terminal leader
   observation**, not an identity error and not group absence. Retain its actual
   birth/UID as the expected leader in `self.groups`, with the origin recorded
   before fallible evidence work. Never fabricate a birth or substitute a
   member's PID as the leader. Leave shared cleanup's UNKNOWN/REAP_PENDING
   interpretation unchanged.
3. If a descendant or leader has disappeared, inspect the **whole PGID** with
   `cleanup_group_enumeration():493-512` under a finite deadline. Skipping is safe
   only after native group absence is established; for the conservative minimum,
   require a valid empty enumeration followed by `killpg(pgid,0)` yielding ESRCH.
   An empty `ps`, empty enumeration alone, a dead leader, or EPERM is insufficient.
   A zombie-only group with a real leader identity should remain tracked for
   reap/settlement, rather than be declared gone early. If an otherwise live
   leader survives a vanished observed member, retain the group and collect
   native member proofs; do not drop the group because that one PID vanished.
4. **Leader terminal, live members:** keep the target. For an existing real leader
   identity plus previously proved live member births, pass those proofs through
   `cleanup_owned_members`; existing cleanup already handles that case. For a
   newly observed full zombie leader, registration alone is insufficient when
   live members are unproved. The conservative minimum must retain an explicit
   unresolved-discovery record and fail closed if bounded owner cleanup does not
   settle the group. For a first-observed ABSENT leader there may be no leader
   birth at all: track that unresolved PGID separately (a new map initialized
   beside `self.groups` at 604, reconciled by `Guardian.cleanup():887-928`) and
   include unresolved targets in the cleanup failure verdict. Do not silently
   omit them or let `all_registered_gone=true` imply they were handled. A missing
   identity must never authorize a signal. This design tolerates benign terminal
   races without claiming successful cleanup of an unproved live group.
5. If the desired scope includes **successfully terminating first-observed
   leaderless groups with unproved members**, that exceeds the minimal safe
   patch. It needs a reviewed member-anchored target representation, native
   birth/UID/PGID proofs tied to observed ancestry, protected-group/reuse checks,
   and explicit cleanup/validator support. Alternatively arrange earlier strict
   registration/proof collection by the owner. Do not implement this by dropping
   the existing identity checks or calling `killpg` from a terminal marker.

Why those qualifications are necessary:

- `Guardian.cleanup():891-896` currently creates targets only for the direct worker
  and `self.groups`. A blanket `except ContractError: continue` can miss a live
  separate group permanently, especially after reparenting.
- `remember_owned_members()` at `m1_b1_process.py:157-171` only records member births
  while a matching leader is live. A zombie leader registered this tick does not
  automatically acquire live member proofs in the loop at outer lines 728-730.
- `CleanupTarget.refresh()` at `m1_b1_process.py:299-315` requires a real expected
  leader identity. Lines 345-353 adopt new members only with a LIVE leader and
  suppress unproved members otherwise. `member_state():246-278` can interpret a
  matching known zombie as REAP_PENDING; `authorize():427-454` still requires a
  live member and native authorization before signaling.
- Consequently, simply “register a terminal marker so cleanup can killpg” is not
  compatible with the existing API. Successful cleanup of known proved members
  and safe refusal to signal unknown members must remain separate outcomes.

### 5. Tests and pins affected by a future fix

No focused `Guardian.tick()` discovery-race control was found in `v25/tests`;
`test_b1_nested_owner_controls.py:84` calls `super().tick()` as integration. Add
finite deterministic discovery controls using temporary evidence stores and
mocked observations, without PG or the sealed lane:

- snapshot PID then ESRCH with group gone; live first query then terminal leader;
  complete zombie leader; and `pid == pgid` observation reuse;
- leader terminal with live **proved** member remains a cleanup target; unproved
  live member / absent leader without birth cannot be skipped or certified gone;
- PID/PGID reuse, mismatched UID/birth, short read, zero errno, EPERM, full/invalid
  enumeration, and bounded pending-reap timeout remain fail-closed;
- observed-only tolerance does not change strict admission, parent, or startup;
  diagnostics identify the failing PID, PGID and native result.

Retain these existing controls rather than changing their expectations:
`test_b1_joint_repair_controls.py:160-175` (leaderless-owned allowed;
unknown/reused/unknown-identity members forbidden), `:201-213` (native result
classification), `:265-290` (matching zombie pending, then native absence),
`:334-361` (zombie timeout/unknown/reuse/permission failures), and `:511-558`
(real argument-1 zombie qualification). That last test already documents the
native API distinction needed here.

Directly verified outer-source pins are `L/LITERAL-SPEC.json:payload`,
`L/STATIC-READ-PINS.json:pins[17]`, and
`L/INDEPENDENT-ACCEPTANCE-INPUTS.json:source_and_validators[0]`; all pin 59,615
bytes and SHA-256 `743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94`.
`L/ROOT-OWNED-VALIDATION.py:54` checks payload, worker, Python closure and external
binding pins. A new source revision therefore needs fresh dependent pins,
closure/control evidence, package manifest/seal and release review. This is not
permission to rewrite any r17j pin. The two checked files
`v25/gate/source_manifest_b1.json` and `v25/gate/b1_input_catalog.json` do not
literally include `m1_b1_outer.py`; do not assume the Rust source aggregate alone
captures this harness change. Trace and rebuild the actual dependent closure.

### 6. Alternative hypotheses and report corrections

| Hypothesis | Specific counter-evidence / limit |
| --- | --- |
| Guardian wall | `m1_b1_outer.py:33` and `G/guardian-capability.json:limits.wall_seconds` both specify 14,400s for full. `F:launch.elapsed_seconds` is 4216.779183292; first-to-last persisted heartbeat delta is 4215.364892s. Line 642 would raise resource/`b1_guardian_wall`, unlike this contract identity error. |
| Source drift | Current outer bytes equal `G/guardian-source.py` exactly at the pinned hash above. Outer/admission before/after hashes match in `outer-result.json`; current admission equals its saved source. Current process owner, ledger and build profile hashes equal capability pins. The failing tick passed the source checks at 643-649; their reasons would be source/terminal-source drift, not process identity. This rules out detected drift as this failure, without claiming continuous attestation between checks. |
| Parent drift | Parent lookup is wrapped; equality failure has its own reason (651-654). Validator also passed its parent binding assertion at `L/ROOT-OWNED-VALIDATION.py:182` before reaching 187. |
| Resources | Across all 4,658 heartbeats, peak owned RSS is **3,354,132,480 bytes**, below 4,294,967,296; minimum free is 14,822,068,224; maximum scratch is 4,676,612,096, below 5,905,580,032; maximum tree entries 32,735, below 250,000. The report's “RSS peak 1.9 GB” is the final 1,928,511,488-byte sample, not the peak. `F:free.end_bytes` separately records 14,223,130,624. No resource reason is recorded; an unsampled transient cannot be excluded universally, but is not evidence for this identity failure. |
| PG/fixture or failed nested candidate command | All persisted heartbeat fixture values and outer `fixture_runtime` are null. `batch/pg-fixture-launch.json`, `b1-pg-runtime-admission.json`, formal candidate evidence and final batch result are absent. Nested summary has expected_count=278, failed=false, errors=[]; independent owner recheck exists. The seven nonzero exits are expected controls. This establishes completed nested checks, not successful unfinished B1/PG acceptance. |
| Worker -15 is the primary failure | `abort-before-cleanup.json` already records the identity exception; launch calls cleanup with `abort=true` at 826. `outer-result.json:cleanup.direct_worker` records `term_requested=true`, `leader_reaped=true`, no cleanup errors; `exit` is `process.returncode` at 849. The -15 is the worker's SIGTERM result, not the guardian's exit. Guardian raises `b1_guardian_batch_failed` at 869; owner evidence records guardian actual_exit=1. |
| Validator line 187 is primary | The guardian abort precedes validator postflight. **Line 187 checks clean nested results and classified/expected exit equality**, which fails because full1 expects 0 and outer classified_exit is 1. The `outer['error'] is None` assertion is actually line **188**, which is not reached. Parent binding, owner cleanup and registered-group absence assertions at 182-185 were passed. The `PG_owner=NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE` label is the failure protocol status, not evidence that PG ran or leaked. |

The successful registered-group cleanup is limited to known targets:
`outer-result.json:cleanup.all_registered_gone=true` and the owner's independent
registered-group checks do not retroactively prove identity/absence of the
unregistered group that triggered the exception.

### Investigator disposition

- **Failing call:** `Guardian.tick()` → `process_identity(pid)` at
  `m1_b1_outer.py:717` or `process_identity(row[2])` at `:719`. Exact argument and
  which call are unrecorded; original group 99842 is excluded. R09 99850 is the
  strongest timing candidate, not a proven PID attribution.
- **Fix:** discovery-only argument-1 observation/terminal handling at `:717-724`,
  complete-group settlement before skipping, real leader/member birth proofs
  retained, and unresolved first-observed leaderless groups explicitly included
  in cleanup's failure verdict (`:887-928`). Strict admission stays at `:689`.
- **Risks:** leader absence does not imply group absence; zombie != ABSENT;
  EPERM/short read/reuse must not become success; a terminal marker cannot authorize
  signaling. The conservative minimum deliberately refuses unproved live groups
  and therefore cannot promise physical cleanup of them. Full member-anchored
  cleanup requires separately reviewed semantics.
- **Coordinator still needs to verify:** decide that conservative scope versus
  member-anchored support; review the deterministic and native finite controls;
  trace all dependent Python/source/package pins; preserve the consumed r17j
  attempt; review and authorize a new revision/fresh FULL1. No exact failed PID or
  native result can be recovered from the present records, and this investigation
  does not unlock FULL2 or establish B1 acceptance.

## Oracle Synthesis

The Oracle group completed 2 lanes (`claude-opus-5-5`, `gpt-6-astra-fast-xhigh`).
The log viewer clipped the tails of both answers in their final sections; the pair
investigator independently checked the same ground, and no material claim below
depends on the clipped text.

| Material claim | Lanes | Checked against | Disposition |
| --- | --- | --- | --- |
| Failing call is the observed-descendant branch (`m1_b1_outer.py:717`/`:719`), not admission (`:689`), parent (`:651`), or worker spawn (`:780`). | both | 279 requests/acks with equal token+hash sets, all already in heartbeat `004657` `request_sha256`; parent wrapped as `MonitorFailure`; operation set only around `tick()`; source pins match. | accepted |
| `99842` is not the failing pid (registered at 4657). R09 children run sequentially; `99850` is the strongest timing candidate; exact pid unrecorded. | both + pair | `observed-group-99842.json`; 282-group set; launch times/durations; `99850` lifetime overlaps tick 4658. | accepted; exact-pid unresolved |
| `process_identity` arg 0 returns `0/ESRCH` for an exited/unreaped child; `cleanup_process_identity` arg 1 returns a full status-5 identity for a zombie; `UNKNOWN` is not `ABSENT`. | both | Native probe; `:468-487`; `test_b1_joint_repair_controls.py:511-558`. | accepted |
| Tolerant discovery is necessary but not sufficient; keep admission, parent, startup, and `require_outer()` strict. | both | Code paths at `:539`, `:651`, `:689`, `:780`. | accepted |
| Do not skip a terminal group on a ps-only/zombie observation; require full PGID enumeration and native absence; empty enumeration is not GONE; live unproved members need an explicit unresolved obligation, not silence. | lane 2; lane 1 table; pair | `CleanupTarget.refresh()` `m1_b1_process.py:298-359`, `authorize()`; `remember_owned_members()`. | accepted |
| A ps row or terminal marker cannot authorize `killpg`; a first-observed ABSENT leader has no birth/UID proof. | lane 2; pair | `refresh()` requires `pid==pgid`, birth, UID; `authorize()` requires a live member and native authorization. | accepted |
| Pre-admitting `DuplexDriver` children or removing `start_new_session` is a broader change with pin/timing/env risks; defer. | both; pair | A4 launch evidence/argv hashes; 0.2 s frame vs 0.5 s tick; cleanup targets `killpg(child.pid)`. | accepted as deferred |
| Add deterministic tick-discovery controls and refresh dependent pins; preserve sealed r17j and gates. | both; pair | Existing tests; `LITERAL-SPEC`/`STATIC-READ-PINS` pin `743be9...`; no focused discovery-race test. | accepted |
| `b1_guardian_observed_group_drift` is the same TOCTOU class and should be re-observed rather than aborting. | lane 1 | Not exercised by this run; the drift check is a separate require at `:718`. | unresolved; design review |
| An inner `owned_b1_command` child (not R09) could be the observed process. | lane 1 | Worker was in `repair_controls` using `DuplexDriver` at 22:13:54; no owned B1 command; no request/ack gap. | rejected for this run |

## Investigation Log

### Phase 1 - Triage of run evidence
**Hypothesis:** The failure is in candidate commands, resource limits, or PG.
**Findings:** All 278 nested terminal results are valid; no unexpected nonzero.
RSS peak across all 4,658 heartbeats is 3,354,132,480 bytes (below 4 GiB);
minimum free is 14,822,068,224 bytes; maximum scratch is 4,676,612,096 bytes;
no PG fixture was launched (`fixture_runtime: null`). The only error is guardian
bookkeeping. The 1.9 GB figure is the final sample, not the peak.
**Evidence:** `guardian/outer-result.json`, `guardian/nested-terminal-summary.json`,
`RUN-FAILURE-R17J-2026-11-17.json`.
**Conclusion:** Candidate/resource/PG hypotheses eliminated.

### Phase 2 - Locate the exact check
**Hypothesis:** The ContractError comes from `process_identity()` called by `tick()`.
**Findings:** `process_identity()` is strict at line 521. `tick()` calls it for: parent
(line 651, wrapped as `MonitorFailure`), new admitted requests (line 689), observed
descendant pid (line 717), and observed group leader (line 719). Parent failures
surface as `guardian.parent_identity` (prerequisite), not `guardian.tick`; all 279
requests have acks. The failing path must be 717/719.
**Evidence:** `v25/harness/m1_b1_outer.py:639-724`; request/ack directories contain
279 of each, with no unacked request; `abort-before-cleanup.json` error category
`contract`, operation `guardian.tick`.
**Conclusion:** Confirmed: observed-owned descendant discovery is the failing path.

### Phase 3 - Identify the observed processes
**Hypothesis:** The observed groups are unadmitted A4 control children, not candidate
commands.
**Findings:** All three saved observed groups (`95369`, `98215`, `99842`) are direct
worker children with `preexec_admitted: false`. `95369` and `98215` are A2 helpers
(`m1_a2_helper.py`, exit 0, leader reaped); only `99842` is an R09 child. At
`22:13:53` the worker was in `run_a4` -> `source_controls` -> `repair_controls`.
`repair_controls` launches five sequential `R09-*` children via `DuplexDriver` with
`start_new_session=True`; each receipt shows `<defunct>` and `killpg0` EPERM.
`99842` (`R09-seed_claim`) was registered at heartbeat `004657`, so line 713 excludes
it on the next tick. The five `run()` durations are `99840` 0.295 s, `99842` 0.277 s,
`99845` 0.278 s, `99847` 0.303 s, `99850` 0.307 s. `99850` (`R09-local-callback-sleep`,
launched `8738667127583`) is the strongest and timing-consistent candidate: launch
22:13:54.9586, frame deadline ~55.1586, SIGTERM/zombie at ~55.16, abort record at
22:13:55.1998, `run()` end 22:13:55.2659. Tick `4658`'s `ps` snapshot at ~55.0-55.1
could see it alive; the identity query just before the 55.1998 abort returned
`0/ESRCH`. `99845`/`99847` had already ended at 54.648/54.951 and are weaker. Exact
attribution is still not recoverable because the failed `ps` row, pid, and native
return were not saved.
**Evidence:** `observed-group-{95369,98215,99842}.json`, `heartbeats/004657.json`,
`batch/repair-controls/R09-*/command.json`, `batch/repair-controls/R09-*/launch.json`,
`v25/harness/m1_a4_contracts.py:575-614`, `v25/harness/m1_a4_pg.py:306-307`.
**Conclusion:** Confirmed: the failing class is an ephemeral, unadmitted A4 control
child; `99850` is the strongest bound, `99842` is excluded.

### Phase 4 - Reproduce the native race
**Hypothesis:** A process visible in `ps` can be unqueryable by `process_identity()`.
**Findings:** Native probe on a disposable child: before reap, `proc_pidinfo(pid,3,0)`
returns `size == 0` / `errno == ESRCH`, so the line 521 require fails; the same child
via `proc_pidinfo(pid,3,1)` returns the full 136-byte identity, status 5, errno 0.
After `wait()`, arg 1 also returns `0/ESRCH`. Thus arg-0 zombie and arg-0 absent are
both `0/ESRCH`; a valid zombie is only observable via arg 1, and
`cleanup_identity_observation()` currently labels it `UNKNOWN` while retaining its
identity. Short reads, zero errno without identity, PID mismatch, and EPERM stay
`UNKNOWN` and must remain fatal.
**Evidence:** local probe; `m1_b1_outer.py:468-487`; `m1_b1_outer.py:515-523`;
`test_b1_joint_repair_controls.py:511-558`.
**Conclusion:** Confirmed: TOCTOU between `ps_snapshot()` (line 655) and the arg-0
identity query (line 717/719); the exact historical errno is not recorded, but the
mechanism is reproducible.

## Root Cause

`Guardian.tick()` discovers unadmitted descendant groups by taking a `ps` snapshot
(`m1_b1_outer.py:655`), selecting pids reachable by ancestry (`:657-665`), then calling
the strict `process_identity()` on each new observed pid and its group leader
(`:717-719`). `process_identity()` uses `proc_pidinfo(pid, 3, 0, ...)` and raises
`ContractError('b1_guardian_process_identity')` unless it gets the exact struct size,
a matching pid, and `status != 5` (`:515-523`).

At the end of the A4 `repair_controls` phase, the worker spawns five sequential,
short-lived `R09-*` children in new sessions (`m1_a4_contracts.py:575-614`,
`m1_a4_pg.py:306-307`). They are unadmitted by design; the guardian's fallback is
supposed to discover them through ancestry. `99842` (`R09-seed_claim`) was observed
and registered at heartbeat `004657`. Tick `4658` then observed a later, still
unregistered child in its `ps` snapshot, but by the time the arg-0 identity query ran
the process had exited: `proc_pidinfo(..., 0, ...)` returns `0/ESRCH` for a process
that is a zombie or already reaped. The strict require treats that as an identity
failure. The tick has no notion of a terminal observed process, so a benign teardown
race aborts the whole launch.

The strongest and timing-consistent candidate is `99850`
(`R09-local-callback-sleep`): launched 22:13:54.9586, frame deadline 22:13:55.1586,
SIGTERM at ~55.16 (zombie), abort record at 55.1998, `run()` end 55.2659. Its receipt
shows only 99850 in the group, so line 717 is the likely call; line 719 cannot be
excluded without the failed row. `99845`/`99847` had already ended at 54.648/54.951
and are weaker alternates. Exact pid/call/native return remain unrecorded; this is a
strong bound, not a proven attribution. The `:719` case (a live member with a
terminal leader) has the same root class but different cleanup implications (below).

The downstream failures are consequences:

1. `launch()` catches the `ContractError`, cleans up, and writes `outer-result.json`
   with `error` set, `exit = -15` (worker killed by cleanup), `classified_exit = 1`.
2. `require(classified_exit == 0)` raises `b1_guardian_batch_failed`; the guardian
   writes `launcher-failure.json` and exits 1.
3. The validator's line-187 `original_outer_terminal_failed` assertion (classified
   exit equality) fails; line 188 (`outer['error'] is None`) is not reached. The
   owner then records `PG_owner: NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`.
4. The "guardian exit -15" in `outer-result.json` is actually the worker's exit, not
   the guardian being SIGTERM'd; the guardian handled the error and exited 1.

## Recommendations

1. **Fix discovery only; keep admission strict.** In
   `v25/harness/m1_b1_outer.py:709-724`, replace the strict
   `process_identity(pid)` / `process_identity(row[2])` calls with a discovery helper
   built on `cleanup_process_identity()` (arg 1), preserving the requested pid, `ps`
   row, returned/expected size, immediate errno, native status, and identity. Reuse
   one observation when `pid == row[2]`. Keep `process_identity()` at `:689` (request
   admission), `:651` (parent), `:780` (worker startup), and `require_outer()` at
   `:539` strict.
2. **Classify the observation before acting.** Explicit states:
   - `IDENTIFIED` with a complete, matching live identity: register exactly as today.
   - `ABSENT` only when `returned_size == 0` and immediate `errno == ESRCH`: the
     observed process vanished. Do **not** skip yet.
   - `ZOMBIE` only with a complete, matching arg-1 identity, `status == 5`, and
     `errno == 0`: terminal leader observation, not group absence.
   - `UNKNOWN` for short reads, zero errno without identity, pid mismatch, EPERM, or
     malformed results: fail closed. Never convert `UNKNOWN` into absence.
3. **Before skipping an `ABSENT` observation, prove group absence.** Use
   `cleanup_group_enumeration(pgid)` under a finite deadline. Skip only when the
   enumeration is empty (or contains only zombies) **and** `killpg(pgid, 0)` yields
   `ESRCH`; record one evidence row. An empty `ps` line, an empty enumeration alone,
   a dead leader, or EPERM is insufficient.
4. **A terminal leader with live members is not a skip.** If a real leader
   identity/birth is available (e.g. a full zombie via arg 1), retain the group and
   pass known member birth proofs through `cleanup_owned_members`; otherwise retain an
   explicit unresolved-discovery target for that PGID, include it in the cleanup
   failure verdict, and never signal from a terminal marker. A first-observed
   `ABSENT` leader has no birth/UID proof, so it cannot authorize `killpg`; if live
   members remain, fail closed with a distinct reason and the member list. This may
   require a new map beside `self.groups` (`:604`) and reconciliation in
   `Guardian.cleanup()` (`:887-928`).
5. **Make the failure diagnosable.** Record the branch (`:717` vs `:719`), pid, pgid,
   query arg, returned/expected size, errno, native status, identity, and the `ps`
   row, once per `(pid, pgid)` to avoid per-tick log growth. Distinct reasons for
   absent / zombie / drift / short-read would have made this failure immediate.
6. **Defense in depth, not a substitute.** `DuplexDriver._cleanup()` already waits,
   but its `killpg0` observation (`m1_a4_pg.py:182-210`) can see `<defunct>` first;
   reaping earlier narrows the window. Pre-admitting these children or removing
   `start_new_session` is a broader revision: it changes pinned A4 launch/argv
   evidence, timing (0.2 s frame vs 0.5 s tick), and cleanup targets
   (`killpg(child.pid)`), and needs its own review. Defer it.
7. **Do not hot-patch the sealed r17j package.** The current attempt is consumed;
   FULL2 remains locked. A new revision/plan, independent review, fresh dependent
   pins, and a new full1 are required. No Git write is authorized for this v25 B1
   line by this investigation.

## Preventive Measures

- Add deterministic `Guardian.tick()` discovery controls using temporary stores and
  mocked `ps`/native observations: snapshot-then-ESRCH with an empty group; snapshot-
  then-ESRCH with a live member; complete zombie leader; `pid == pgid` reuse;
  short-read/EPERM/zero-errno/pid-mismatch fail-closed; PID/PGID reuse; bounded
  pending-reap timeout.
- Keep the existing joint cleanup controls unchanged: leaderless-owned allowed;
  unknown/reused/unknown-identity members forbidden; matching zombie pending then
  native absence; real argument-1 zombie qualification
  (`test_b1_joint_repair_controls.py:160-175`, `:201-213`, `:265-290`, `:334-361`,
  `:511-558`).
- Trace every dependent pin before editing: `LITERAL-SPEC.json:payload`,
  `STATIC-READ-PINS.json:pins[17]`, and
  `INDEPENDENT-ACCEPTANCE-INPUTS.json:source_and_validators[0]` pin the 59,615-byte
  guardian at `743be9...`; `ROOT-OWNED-VALIDATION.py:54` checks the payload/worker/
  closure/binding pins. A new revision needs fresh pins, closure/control evidence,
  package manifest/seal, and release review. `v25/gate/source_manifest_b1.json` and
  `v25/gate/b1_input_catalog.json` do **not** literally include `m1_b1_outer.py`; do
  not assume the Rust source aggregate covers this harness change.
- In the acceptance runbook, classify "all 278 nested terminals valid + guardian
  bookkeeping error" as a harness failure, not a candidate semantic failure. It still
  consumes the attempt and does not establish B1 acceptance; do not retry under the
  consumed r17j package.
