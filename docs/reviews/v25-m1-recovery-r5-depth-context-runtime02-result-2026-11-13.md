# R5 depth-context runtime02 — measured result and repair proposal

**THREE CONTEXTS MEASURED; SOURCE_READY / HOLD for proposal review only.** Exactly A/B/C ran once, producing36 captured rows. No formal source edit or full run occurred. B1 UNVERIFIED / M1 INCOMPLETE / PG NONE_NOT_ACQUIRED.

## Result and its limits

Both array and object shapes have the following observed results, using the unchanged `v25.vectors.generate_m1.semantic_view` and identical input size/SHA for each shape/depth across contexts:

| Depth | A: approvedvenv single script | B: controlled added exec | C: exact current FULL entry |
|---:|---|---|---|
|9995|accepted|rejected|rejected|
|9996|accepted|rejected|rejected|
|9997|accepted|rejected|rejected|
|9998|rejected|rejected|rejected|
|9999|rejected|rejected|rejected|
|10000|rejected|rejected|rejected|

All30 rejections are `failure_phase=python_decode`, `error=RecursionError`, `category=null`; accepted arrays are list and objects dict, with null error/phase. Accepted canonical byte sizes/hashes are recorded; large input/canonical payload bytes were not written. `OBSERVATIONS.json` contains the exact36 rows extracted from original raw stdout, including context/shape/depth/status/type/phase/error/input size/SHA and canonical size/SHA. Its `raw_sources` pins bind all three original streams. This is an experimental observation difference, not product acceptance.

A's captured callsite has one active module frame. B has PROBE.py plus ADDED-EXEC.py:9; C has PROBE.py plus the unchanged FULL bootstrap `<string>`:190. The same imported semantic_view code SHA is `5df73937b3f3304e331b84d199bf665cd1a36956d795ffb65bced411d7871c8a`. All three use byte-identical10194-byte PROBE.py / SHA `94b460dc91d760631a8ee55e0a812ba6fc19b05b8d5409ffecb5df95a120bec1`, the same approvedvenv,135-file closure and interpreter defaults (recursion1000/int digits4300; isolated1/site enabled/bytecode disabled). No counter, recursion limit, profile or oracle was changed. Payload-compiled code hashes are retained separately; imported semantic_view code and input hashes agree.

The controlled added exec context changes the observed boundary behavior, and the actual qualified FULL context matches B for all12 cases. This confirms the entry-context cause in this tested range. **It does not establish the prior predicted B/C max9995:**9995 itself rejects in B/C; no lower depths were authorized or measured, so their exact cutoff remains unknown. It does not establish that no other cause can exist in the full runtime. The original failed full's specific shape/depth/acceptance remain **NOT_CAPTURED**, with no backfill from these observations.

## Exact placement correction and admission

Private root `prompt-exports/v25-m1-recovery-r5-depth-context-20261113-01/`; fresh freeze SHA `7bd3ca3afc7de49ed4c48dd545dceeaa80e34dbf2949abfc5fbd51e00d43652a`. Binding wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b, branch v25/m0-baseline, HEAD324ca7396b7f72ce5de8555766162bed618a630f, source743/`656e59b95e595c6a6d6c76e4d93ccdb53f235890355d0f165d92fd0b121969fa`.

`BODY-MECHANICAL-DIFF.json` and actual PREPARE.py prove all five bodies equal probe01 after owned runtime path rebinding only; PROBE.py is byte-identical. `PLACEMENT-CONTRACTS.json` records the only functional correction: remove exactly the leading `/usr/bin/sandbox-exec`, `-p`, policy from the controller argv. Its historical guard-profile metadata field is retained but no guard is applied to the controller. Launcher and monitor-owning controller run outside the guard. Every A/B/C child retains exactly `/usr/bin/sandbox-exec -p` with policy `(version 1)\n(allow default)\n(deny network*)` (actual newlines, no trailing newline). All three probe plans mechanically equal old plans after owned path rebinding; controller plan differs only by that prefix removal and current controller payload path/hash. No other functional helper change or preparation failure occurred in runtime02.

Complete launch-supplied argv/cwd/explicit clean environment are preserved in OWNER-LAUNCH.json, CONTROLLER-PLAN.json, A/B/C-PLAN.json and original owner intent files. Controller and all child observed cwd/environment match their plans. The unchanged scanner checked structured plans and canonical encoded duplicate argv intents before Popen. Native finite-owner records retain actual argv, environment-dependent launch, spawn/observed PGID, raw streams, monitor samples and cleanup. C is the exact current `full_entry_argv(...,layer=worker,original135closure)` route: pre-site/site execve has identical PID/birth, no_site changes1→0, and root/payload/closure/approvedvenv/dependency-origin qualification completes before project imports. The existing import finder and dependency qualification remain active. A/B payload preamble also qualifies the same runtime before project imports. No PG/DB/corpus/Rust full was invoked.

## Original processes and cleanup

| Process | PID / PGID | PPID | Original birth | Exit |
|---|---:|---:|---|---:|
|Foreground owner|74502 /74502|67491|[1794499556,7294]|0 (tool)|
|Controller|74567 /74567|74502|[1794499559,405921]|0|
|A|74716 /74716|74567|[1794499561,442397]|0|
|B|75100 /75100|74567|[1794499561,803598]|0|
|C, both site stages|75413 /75413|74567|[1794499562,137162]|0|

A/B/C elapsed322436250 /267406417 /363425750ns. Controller business loop elapsed2779002334ns; the outer finite-owner terminal preserves its own complete command elapsed. Controller and all three probes have empty stderr, no timeout/cancellation/resource_reason/monitor_failure/terminal_evidence_errors, leader_reaped=true, group_observation=GONE, group_gone=true, cleanup_errors[], and no stop signal requirement. Tool session65602 returned actual exit0. `PROCESS-DELIVERY.json` retains original identities and complete terminals; `TOOL-TERMINAL.json` retains actual preparation and execution receipts. No independent owner-group disappearance claim is invented.

Original outer owner10 samples: max observed controller-group RSS301187072B, max private scratch13377536B, min free23849943040B. A/B/C each have one original resource sample; these short commands do not establish hard peak-memory bounds. Existing sampled2GiB group RSS,8GiB free,32MiB output,15s child/240s controller/1800s total, original scratch limits and additional private128MiB allocation cap stayed unchanged. These observations cover only this reproduction; they do not prove full-resource acceptance.

## Preservation and concrete proposal

BEFORE.json, AFTER.json and OWNER-AFTER.json are byte-identical12423858-byte files / SHA `63384f248644d98dfc6b103426808321b66124aa22ff49ae985187b200b52f41`. As in probe01, the snapshot covers source743 and typed source metadata,174 protected explicit hashes, exact135closure membership/interpreter link, binding/HEAD, profile/provenance/historical evidence, coordination log, original full report/inventory/terminals/static package and31439 old-full typed metadata rows. FROZEN.helpers additionally protects all77 probe01/root/report records by exact metadata and file hashes. Final read-only checks matched these protected inputs. No old failure, report, source, profile, oracle, vector, coordination log or static package was rewritten or chmodded. Old full payloads outside explicit hashes were not replayed through a new audit framework.

`REPAIR-PROPOSAL.md` / SHA `c09063d546122ea5dcfeed086b7234c264677383ab5adec26747b60448b1cac9` is the concrete proposal, not an implementation. Proposed formal scope is only `v25/harness/m1_b1_outer.py` FULL code construction/terminal handoff and `v25/tests/test_b1_full_entry.py`. Compose the unchanged validated payload as the final top-level suffix of one native `-c` module after the existing qualification prelude; remove the persistent `exec(compile(payload))` handoff. Bind the embedded suffix byte-for-byte to the stable on-disk payload size/SHA, restore validated __file__/argv/module values, and finish root/approvedvenv/closure/origin qualification before project imports. Keep R1/default paths byte-identical and reuse the existing pre-site/site sequence and finite owners. Proposed syntax/composition and shared-global compatibility checks are explicit; no generic source rewriting or evaluator replay is proposed.

Existing entry/R4 receipts remain immutable historical results; they cannot qualify changed FULL code/source/argv pins. A future admitted implementation must retain all original21 facts/IDs/reasons, R1 defaults and original8 R4 controls/68 checks, and requalify the affected FULL candidate. F08/F09 should prove one active module frame and both frozen depth boundaries without changing the profile. Full284 and every original obligation/count/budget/producer-evaluate-seal-consume/early-late check remain strict; no partial266-command join is allowed. No further qualification or full is scheduled here.

Delivery: original raw streams/intent/spawn/terminal evidence,36 rows, process/provenance and before/after snapshots, narrow proposal, SOURCE-READY.json and DELIVERY-MANIFEST.json. **SOURCE_READY / HOLD is proposal-review readiness only. Root inspection is pending. B1 UNVERIFIED / M1 INCOMPLETE. No further execution or source change.**
