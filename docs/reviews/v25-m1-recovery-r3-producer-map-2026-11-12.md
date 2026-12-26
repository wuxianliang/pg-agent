# v25 R3 producer → consumer map — 2026-11-12

Status: **static candidate only; controls UNRUN; R3 NOT RELEASED; B1 UNVERIFIED / M1 INCOMPLETE / PG NONE**. Frozen recovery plan SHA256 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6`, §§3.3.3–3.3.5, 3.14, 3.17 D2/D3, 6.2–6.3. R2 upstream report SHA256 `0d0777b8b365c9bda41f9d82476448539bd9ca8fb591bfd928420eff272f9cb2`, manifest `d3729adf53c2933eb22f36351a90fad46a04d572db803582346da87307674eba`; no upstream result is relabeled as R3 runtime evidence.

`R` is the physical worktree named in the plan; `S=builder.store.path`, `G=builder.guardian_root`, `H=builder.home`. Paths below are exact producer expressions relative to these actual per-batch roots, not claims that future outputs already exist. S = conclusion from source; U = real production/qualification not executed. Every dynamic obligation below applies separately to both R5 fresh batches.

## Boundary and source ownership

Only `m1_b1_phase_facts.py`, `m1_b1_suite.py` and new `test_b1_recovery_seams.py` change in this R3 candidate. `m1_b1_regression.py` and `m1_b1_resolutions.py` remain byte-identical, as do R1/R2 recovery controls. Original statement order, case lexical return, comparators, pinned ORDER matrix, uncached fact bodies and seal owner/schema remain. No original-eight-control, B1Inputs.capture, compiler, PG, provider, network, archive or Git operation is part of this delivery.

Root accepted the separate external-binding loss at `m1_b1_pg.a4_detector_builder`: its four-argument `A4DetectorInputs(...)` reconstruction would lose the new fifth `external_binding` field. Root assigned the binding sibling exactly one constructor keyword pass-through plus a pure no-PG view test. This R3 agent leaves that file untouched. The joint source pin must include the sibling's final disposition and bytes; this report does not claim that sibling fix is already tested.

## Prefix, final validation, and evidence ownership

| Producer / timing | Exact paths / fields and hash input | Consumer / expected normal transition | Failure classification / evidence level |
|---|---|---|---|
| `B1Build.compile_candidate`, inherited `Build.toolchain/graphs`; before formal suite | Exact 23 labels appended below, actual rows in `builder.commands`, `S/commands/<label>.json` and `-intent.json` | `run_formal_candidate`: original outer qualification → `validate_compile_prefix` → original `begin` → original cases/native/prior/A4; compile statements unchanged | Missing/reordered/duplicate prefix: `b1_phase_compile_prefix_order`; U real compiler prefix, S dispatch |
| `B1Build.assert_stable`, original `DependencySources.verify` | Actual H dependency source tree, approved archive manifests and exact marker bytes, original builder/source/input identities | Prefix calls original checks before and after the same `_command_files`; no receipt substitutes for real-tree verification | Original source/tree/marker reasons; no weakened verifier, no preinstalled markers; U real tree in this candidate |
| `B1Build.command`, before/after each owned invocation | Intent fields `argv, guarded_argv, environment, cwd, expected_exit, source_aggregate, dependency_before, profile_sha256, cargo_build_jobs, build_profile_sha256, monitor_tool`; final row includes all terminal fields and `label, stdout, stderr, dependency_after` | `_command_files` compares final to builder row with unchanged `typed_equal`; intent fields to final; build jobs int1, source/profile/guardian env and real monitor identity | Original typed/command-policy reasons; dependency helper validates exact four fields, approved manifest/package/file counts and marker monotonicity; S |
| Guardian + admit, before command exec | `G/requests/<token>.partial` + `.json` same identity/bytes; `G/acks/<token>.json`; `G/inner-expectation-<token>.json`; token exactly32 lowercase hex | `_command_files` reuses original `ledger.expectation`, binding, actual guarded argv SHA, ACK PID/PGID/argv/request SHA | Original ledger/schema/admission reasons; no second validator, no changed admission/owner; S |
| Original finite inner owner, terminal publication | `S/owner/<pid>-<12hex>-intent.json`, `-source.py`, `-result.json`, `-partial.stdout`, `-partial.stderr`; result has exact original terminal schema | Original `ledger.check_terminal` validates source, intent, actual exit, typed terminal/cleanup/raw. `_command_files` also compares every original terminal field to final row | Actual failure/cleanup/monitor/resource/terminal errors reject. Expected compile negatives retain their recorded expected exit. U actual terminal |
| `B1Build.command`, after original terminal | `S/commands/<label>.stdout/.stderr`, `-resources.json`, `-terminal-check.json` | Raw path exactly label-owned; streamed file size/SHA equals row and owner partial; nonempty original samples, no cancellation/timeout/resource/monitor failure | `b1_phase_command_result`, `b1_phase_command_raw`, original typed reasons; S |
| `validate_compile_prefix`, only after all early checks succeed | `S/b1-phase-facts/compile-prefix.json`: **only** `count, order_sha256, evidence`; order SHA = SHA256(canonical([SHA256(canonical(row)) in order])); evidence refs each `path,size,sha256` of `_command_files` exact files | `_PREFIXES` WeakKeyDictionary binds same builder/PID/birth/candidate/S/G and receipt; it does not register a session, evaluate facts, or mint a seal | Duplicate/bad builder, wrong outer/birth/candidate/ref reject; U actual early gate |
| `begin` and terminal `validate_complete_commands` | Same prefix receipt and exact evidence refs; final `builder.commands` must have **284** rows | `begin` requires same-batch prefix correspondence. Final gate after unchanged assessment revalidates correspondence, original tree, and `_command_files(builder, builder.commands)` for all284; no prefix removed | `b1_phase_prefix_binding/correspondence`, `b1_phase_complete_commands`, same full validator errors; U real final284 |

Prefix has a separate `prefix-guardian-*` freshness-evidence namespace so its original qualification checker cannot collide with `begin`'s original `guardian-*` names. No phase-facts receipt field or evaluator/seal capability is added. Original seals still digest their entire observed command sequence. Complete final validation is an additional mandatory same-validator call, not a replacement for original phase capture/consume validation.

## Common readset contract

| Producer / path | Exact schema / hash input / write timing | Normal mutation and consumer | Failure / R5 obligation |
|---|---|---|---|
| `capture_file(path)`; all source, input, command, fixed and tree-file domains | Present record: `path,stat,xattrs,sha256,ancestors,private`; stat exactly `st_dev,st_ino,st_size,st_mode,st_uid,st_gid,st_mtime_ns,st_ctime_ns`; SHA hashes original bytes streaming; absent record: `path,absent=True,ancestors` | O_NOFOLLOW + fd/path/ancestor/xattr before=after; private evidence requires0600/current UID; original journal fixture modes retained without chmod | Existing file/type/size/private/open/read/path-drift reasons; all actual producers U |
| `_ancestors` | Present `path,device,inode,mode,uid,gid,xattrs`; absent `path,absent=True` | Parent sibling additions may change directory member list/size/mtime/ctime, which were never frozen ancestor fields; identity/permissions/xattrs remain exact | Original ancestor schema/ref and identity reasons; no new ignore |
| `_closed_tree` | Root either `root,absent=True` or `root,members`; member file as above; directory `path,directory=<exact stat>,xattrs,ancestors`; one approved negative link `path,rejected_link=<stat>,target,xattrs,ancestors` | Full owned subtree membership frozen after producer return. Only `S/copy-order-controls/symlink/workspace/extra.rs` can remain the original negative link, pointing to that workspace's `crates/pump/src/db.rs` | Missing/extra/type/symlink/count errors; no /tmp glob |
| `_base_files`, original begin | Exact source files; external files; Python provenance; tools/monitor/drivers/binaries; all copied inputs; extra/mutant/config inputs; approved cache archives/index files; every manifest source file and already-seen `.cargo-ok`; G capability/source/admission/worker intent/spawn/admission refs | `S/b1-phase-facts/base-readset.jsonl`, original begin; base S/cwd closed tree. Later phase `_capture` adds only base paths newly bound since begin | `_validate_base` hashes/read-validates immutable stream before/after evaluation and consume; U complete current input identity |
| `_readset_rows` | `ancestor/file/directory/negative_link` row `{kind,record}`; tree `{kind,root,count,membership_sha256}`; ancestor refs replace inline records; tree membership SHA hashes canonical ordered paths; duplicate physical file may differ only in ownership `private` role while every other captured field stays exact | Original row writer and stream reader unchanged; `_validate_readset_stream` uses one row at a time and verifies all ancestor uses, actual membership and current stat/bytes/xattrs | Original exact schema/ref/duplicate/orphan/line-bound errors; no writer/schema migration |
| `_capture` around original evaluator | Exact `_FIXED`, `_TREES`, command files and A3/A4 additions; before then original uncached evaluator once then after | `_same_readset` explicit stack replaces only old two-deepcopy normalization. Only a record whose exact `path` is in `_journal_paths` successful-reader set may omit its `stat.st_ctime_ns` from comparison. Other stat, bytes, xattrs, ancestors and directory fields remain exact | Small equivalence controls pending. No generalized ignore; original transition list still records successful reader file ctime change |
| Original `evaluate_phase/consume` | Phase document fields unchanged: `format,name,candidate,session,birth,root,common_base,evaluator_source,facts,ctime_transitions,phase_return_sha256,command_digests,readset`; fixed fresh live return, fact and readset file SHAs | Original WeakKeyDictionary session/PID/birth/candidate/root/Guardian binding, original evaluator code identity/direct caller, original prior→A4 state machine; consume only after both phases | Original qualification/order/live-return/source/readset/receipt errors; historical receipts and prefix never mint new seal |

## A3 producer and mutation joins

| Original producer | Actual path(s), exact consumed fields / schema | Timing / hash domain / legitimate mutation | Consumer and failure classification |
|---|---|---|---|
| `m1_a3_contracts.prepare` | `S/journal-case-set.json` exact pinned `v25/tests/fixtures/m1_a3_cases.json`; `journal-requests.jsonl`: `id,path,query_effects,query_runs,appends,faults` plus conditional `mkdir_peer_mode`; `journal-python-observations.json`: array of `id,observed` | Before `a3-full-762`; document original bytes and profile identity; requests canonical lines; existing fixture modes created by original producer | `_journal_paths` exact case document/request IDs/762/path expressions, original compare and fixed capture; original set/binding/schema/semantic reason |
| `prepare`, actual Rust `a3_journal_driver` replay | `S/journals/<index>[/new]/journal.jsonl`; absent files recorded explicitly. `journal-responses.jsonl` rows `id,output`; required output fields `fd_count_before,fd_count_after,trace,open,retained_hex,live_lock_reacquired`, family-specific original fields retained | Original Rust can create/repair/append/poison; captures occur **after** original run_prior returns. Subsequent successful-reader `python_existing/HostJournal.open` can change only allowed file ctime, from original fchmod path. Not an exemption for failed readers/directories/bytes/xattrs | `_regression_facts_uncached(A3)` original762 compare; SHA document=canonical document, requests=canonical request array, response=raw JSONL; original fd/lock/fault/io-order/snapshot/retained-byte reasons |
| `test_m1_a3_journal.comparator_controls/python_holder_pair` | `S/detectors/**`, `S/python-holder/**`; original detector result cases; holder `status,cases,same_inode,actual_python_read` and underlying request/response/journal/command artifacts | After replay compare; detector mutations affect copied response artifacts; holder artifacts belong to exact tree | `_TREES[A3]`, original comparators and producer checks; no changes permitted across evaluator captures |
| `m1_a3_review_controls.regeneration_controls`, `m1_a3_regenerate` | `regenerated-seed-0.json`, `regenerated-seed-1.json` exact fixture bytes; `regeneration-controls.json`: `status,runs,independent_inputs`; runs `seed,size,sha256`; `host-source-provenance.json` original provenance object | Seeds0,1 independent generation after replay; each bound to builder inputs; no regeneration during late consume | uncached A3 checks two exact command labels and exact bytes; base/phase inputs bind provenance sources; original regeneration/source errors |
| `response_drift_controls` | `response-drift/**`, `response-drift-controls.json`: `status,cases`; rows `original,private_mutated_copy,before,after,reason` | Copies responses, mutates only copies, binds then removes copied extra-input bookkeeping after exact expected rejection; original responses preserved | `_TREES/_FIXED[A3]`, original `a3_replay_input_drift`; no exemption for changed originals |
| `lock_pairs`, `m1_a3_locks.execute` | `rust-holder/**`, `rust-holder-digest/**`, `rust-holder-whitespace/**`, `rust-holder-false/**`; `lock-controls.json`: `status,cases`; row `label,expected_exit,status,reason` | One normal holder and three tamper negatives; their intended exits remain0/1; original three lock obligations include Python-holder path | uncached A3 exact four ordered holder labels, original command_facts, plus `python-holder-rust-contender`; original holder bytes/terminal reasons |
| `host_required_mutation` | `required-mutant/**`; result `status,reason,baseline_journal_sha256,mutant_inputs_before,mutant_inputs_after,request,response` | Isolated workspace changes required-field condition, builds/replays real mutant, then expects exact `a3_append_fault`; input snapshots equal; normal main source/target never changed | uncached A3 exact reason and input equality plus both mutant command proofs; closure/tree binds all artifacts; U real mutant |
| `m1_a4_suite.run_regressions`, `m1_b1_regression.run_prior` | `a3-mismatches.json`, `prior-regressions.json`, `b1-prior-regressions.json`; live B1 return `adapter,source_aggregate,prior,applicable_a2_controls,commands,old_validators_changed,business_pass,reconstruction` | A2/A3 replay→original comparisons/controls→B1 reconstruction→write return; exact prior `a2=224813,a3=762,locks=3` | `_check_live_return` raw persisted-vs-live canonical digest and exact counts; A2/A3 seals only after actual return. No early capture of ungenerated outputs |

A2 inputs/reconstruction/control trees are also in exact coverage below: original `m1_a2_contracts.prepare`, `test_m1_a3_journal.verify_a2_inputs`, `m1_b1_prior_controls.prior_a2_controls` and `m1_b1_closure_controls.closure_controls` remain producers. A2 fact hashes request/response **raw bytes**; expectation identity hashes canonical expected array. Both original A2 comparisons and the final uncached compare remain; the new evaluator boundary observations bracket the latter without moving or replacing its body.

## A4 ownership, raw/semantic SQL and responsibility joins

| Original producer | Actual path / exact fields | Timing / normal mutation / hash input | Consumer / rejection and dynamic obligation |
|---|---|---|---|
| `start_phase(builder,'a4')` | Every exact `_FIXED[A4]` and `_TREES[A4]` path below must be absent and not symlink | After original prior seals, **before** closure/source/control/fixture producers. Capture remains after run_a4 return, not moved before production | `b1_phase_preexisting_output`; U R5 rejection timing |
| `m1_a4_contracts.source_controls` and its named nested controls | Source/control files and trees indexed below; source result fields `status,copy_order_controls,claim_boundary_controls,core_functions,setup_actions,python_ast_files,local_rust_tests,rust_tests_executed,exact_responsibilities,pg_executed,a4_acceptance,m1_complete,repair_controls,int_limit_controls,bootstrap_retention_controls,held_commit_controls,sql_witness_controls,evidence_namespace_controls,sql_call_projection_controls,install_source_controls` | Original source checks call original controls once, before fixture; original negative trees may contain deliberately failed cleanup or approved symlink; no source/control body altered | `_capture` freezes original opaque control-file bytes and exact trees; their original producers validate semantic result schemas and exact failure reasons; no fake clean classification |
| `m1_b1_fixture.AdmittedFixture.__enter__`, `register_fixture_runtime` | `b1-pg-runtime-admission.json`: original runtime request (`kind,token,path,device,inode,uid,mode,registering_pid,created_ns`); `pg-runtime-ownership.json`: `format,runtime_directory,trusted_temp_root,instance_id,instance_started_wall_ns,recorded_wall_ns,owner_pid,owner_parent_pid,owner_pgid,owner_thread,device,inode,uid,mode,directory_created_ctime_ns` | Newly allocated exact `/tmp/v25-m0-pg-*` instance; register/ACK runtime **before helper**. Live runtime changes normally during PG execution; it is not frozen as a live closed tree | `_fixture_inputs`, original ownership helper and Guardian; exact runtime token/request/hardlink/ACK/device/inode/owner parent, created_ns before helper request; no broad /tmp scan |
| Same fixture, `admitted_argv` | `pg-fixture-launch.json`: `argv,admitted_command,admission_token,profile_sha256,images,sources`; `b1-fixture-spawn.json`: `pid,intended_pgid,admission_token` | Helper launch intent precedes actual Popen; spawn record immediately after actual handle assigned to original setup singleton | `_fixture_inputs` checks self-process admission/ACK and PID=PGID/spawn token; same actual approved command hash; U R5 helper |
| `m1_b1_pg.run_pg`, actual DuplexDriver | `b1-pg-driver-admission.json`: `argv,command,token`; `pg-driver-policy.json`: `argv,profile_sha256,images`; `pg-driver/command.json`, `launch.json`, `stdout`, `stderr` original DuplexDriver schema | Third **distinct** token is driver admission. Actual argv is admitted guarded driver, bootstrap only stdin; no new product connection | `_fixture_inputs` checks self-process token/ACK/actual leader; `_check_live_return` exact command=result.command, launch equality, returncode0, groupgone true, errors empty, raw sizes/SHA/observed_bytes/truncated false |
| `fixture_policy` before/after | `pg-tools-before.json`, `pg-tools-after.json`: `profile,images,sources` | Same actual tool/image/source identities before/after fixture; every referenced image/source enters files readset | `_fixture_inputs` exact original policy equality and actual file capture; original tool drift failures |
| `RetainedFixture._remove_runtime`, original cleanup | `pg-fixture-terminal.json`: `format,instance_id,owner_pid,owner_parent_pid,owner_pgid,instance_started_wall_ns,disposition,actual`; actual failure receipt carries `runtime_directory,state,cleanup_failed,exists,private_directory,retained,ownership` plus actual inspection fields | Normal instance CLOSED, cleanup not failed, exact runtime removed; terminal `NORMAL_DISPOSABLE_REMOVED`, actual.exists=false, retained=false. No live stat required for removed normal root | `_fixture_inputs` checks same instance/owner/S parent/device+inode admission and absent runtime; uncached A4 requires exact original format/disposition. A failure/UNKNOWN is not normalized to success |
| `bootstrap_retention_controls`, original owned_runtime_path | `S/bootstrap-retention-control/pg-failure-retained.json`, its exact referenced separate runtime root/bootstrap/sitecustomize.py | Intentional no-PG retained bootstrap control is a **different** runtime; original ownership function validates PID/parent/PGID/start/instance/trusted root/dev/inode/0700/UID, then exact two-level membership | `_fixture_inputs` captures exact retained file0600 and closed tree; no guessed /tmp prefix search or delete authority; U actual retained instance |
| `RecordedReplay.event` after original `Replay.event` | `b1-a4-semantic-frames.json`: each `event,request,spec,parent,held,context,expected,audit_rows`; `a4-responses.json`: original per-result `id,parent,request,output`/original emitted result rows | Captures original expected/request/context/held before original event, then actual expected/audit after; emitted after real driver return. Clock journal and claim/fault files listed below | `recheck_frames`: exact retained event/result join and every original semantic comparator (reader/install/numeric/math/rpc/raw/clock/transaction/fault); source/count/case comparisons unchanged |
| Original Replay claim/fault/clock paths | `claim-boundaries/{True,0,-1,1,300000,300001}.json`; `fault-held-observations/<SHA256(cid UTF-8)>.json`; `clock-journal/journal.jsonl` | Exact claim names derived from actual retained requests. Fault names derive only actual unique `fault-held` audit IDs and each record.id equals cid. Clock path from actual frames is exact S path | `_capture(A4)` exact membership/identity, original semantic comparators; `b1_phase_clock_journal_path/claim_members/fault_members/fault_identity`; U dynamic collections |
| Original `A4Witness.finish` / `write_sql_evidence` | `a4-server-log.txt` raw slice; `a4-sql-observations-before-validation.json` and `a4-sql-witness.json`: `pairs,connections,statements,startup_pids,calls,users,poisoned_pids,duplicate_error_statements,raw_log`; raw_log `size,sha256` | Slice actual server log after original offset; parse actual same-run connection/statement/parameter evidence; write raw observations before validate then validated view. Preserves original five SET statements, transaction sequence, login/routing/two product connections and startup partitions | `validate_sql_record`, retained `recheck_frames`, `_check_live_return` requires two semantic views equal and raw_log exactly current raw file size/SHA; no re-encoded SQL view substitutes raw |
| `Replay`, original public I/source checks | `a4-install-source-inputs-before-validation.json`: `install_rows,source_results` | Persist actual public install/readers I and independent descriptor::text before check_install_sources; original PGNUM A/D/H/N/P/I byte domains and no-P→A qualification remain | Original check_install_sources repeated by uncached A4; full24672 actual IDs and canonical numeric-ID digest; no new schema/SQL |
| `m1_b1_pg.run_pg`, original permissions controls | `a4-pg-result.json`: `status,cases,numeric_cases,numeric_ids_sha256,source_checks,permissions,sql_record_sha256,command,server_version_num,approval_qualification,a4_acceptance,m1_complete`; permissions exact admin42501 then service42501 or unauthorized | Real driver/witness return first; permission observer checks are their original fixture-only domain, not a third product connection. Same runtime; server180004; numeric24672; B3 not granted | `_check_live_return` exact permission array; `_regression_facts_uncached` exact result/version/count/B3 qualification and semantic frames |
| `m1_a4_contracts.detector_controls` through original B1 detector view | `a4-detectors/result.json`: `status,cases`; ordinary detector row `id,reason`; four runner rows `id,command_reason,groupgone`; cleanup-negative original groupgone=false remains a tested negative | Mutates actual successful replay/SQL evidence or isolated copied tree/binary/cache; exact preexec zero-command/marker negative preserved. Four runner rows bind actual original runner-controls terminal evidence | `_check_live_return` exact original27 IDs (not count alone); original detector `exact_case_set`; all27 routes indexed below; no extra detector execution in R3 |
| Original `responsibility_receipts` | `a4-responsibility-receipts.json`: each `id,executor,checks,evidence,status`; evidence branches: detector `file,case`; permissions `file,domain,cases`; PGNUM sources `file,numeric_ids_sha256,source_domain,approval`; remaining actual parent-grouped `file,request_ids`, plus `sql` for sql_witness | One output per original document.cases in original order. Actual requests/results, actual permissions, actual27 detectors and actual numeric_seen24672 supply each branch; exact229 source proposals retained | `_regression_facts_uncached`: exact_case_set required_ids,229, every status PASS_EXECUTED, ordered id/executor/checks == original spec; all229 source pointers/checks indexed below; U all actual receipts |
| `m1_b1_regression.run_a4` return | `b1-a4-regressions.json`: `adapter,source_aggregate,a4,responsibilities_sha256,sql_sha256,detectors,old_validators_changed,business_pass,B3_qualification` | **Legacy field responsibilities_sha256 hashes canonical a4-response ROWS**, not229 receipts. SQL SHA hashes canonical whole SQL record. Uncached A4 facts separately hash canonical229 receipts and canonical semantic frames | `_check_live_return` live digest and raw persisted equality, rows SHA, SQL SHA == result.sql_record_sha256, exact detectors/permissions/actual driver/raw; original semantics not renamed |

## Observations and current budget knowledge

New small observations at case return/catalog lexical release, prior/A4 boundaries, capture/evaluator/readset-compare and seal-consume boundaries contain `boundary,monotonic_ns,commands,outer,inner,qualification`. They reference original immutable heartbeat path/SHA with domain `outer-owned`, same sample monotonic time and Guardian, same S/source/full capability and admitted worker PID/PPID/PGID/birth. Worker RSS is projected only from that heartbeat's observed_owned PID row; missing PID is explicitly UNMEASURED. Owned RSS remains the original value including original parent accounting. Inner reference uses the exact last command resource file, row digest, sample index/time and original admitted process identity; it stays `inner-group`, never owned or worker RSS. Both expected and admitted process birth must match. No sampling subprocess, monitor, heap dump, large object copy, catalog rebuild or evaluator duplication is added.

Original continuous Guardian/inner sampling and all ceilings remain. Small witnesses cannot qualify a full memory result; the A2 evaluator boundary brackets its existing final full compare, while original prior compare remains inside unchanged run_prior. `b''.join`, catalog reload and original uncached evaluator costs remain explicitly U for full peaks.

Current input **measurement is pending the joint-source barrier**. Available R2 actual source/readset/predecessor evidence is immutable; its old observations do not measure new/future full metadata. Actual xattrs use original Darwin ctypes collector (`archive_xattrs`, list-name1MiB/value16MiB bounds), never unavailable os.listxattr. Stream metadata rows still cap1MiB, and exact serialized row overhead/hex expansion may exceed that for a legally large xattr; this is a conditional representability issue, not a demonstrated current defect. No new metadata ceiling, truncated xattr or generalized ignore is introduced. After joint pin, qualification must measure actual available current readset maximum row/name/value sizes and record exact offending paths or bounded maxima; future real A3/A4 productions must be measured in R5. If legal produced metadata does not fit the existing writer/reader contract, stop and seek the plan's named synchronized schema change, not adjust this gate silently.

## Readset and review handoff

The reviewer readset is the union of the frozen plan/coordination/R2 report chain; source-before copies; three changed source files; unchanged contracts/helper/verifier/ledger/owner/Guardian/admit/identity/build/suite/regression/resolutions/reference source; original A2/A3/A4 producers, case fixtures and vector/SQL inputs reached by them; and new public reports/private static materials. Joint freeze must enumerate exact source set and typed stat/xattrs plus predecessor rows/sets, without default externalidentity capture, and then independently compare before/after. Source pins in the R3 result are per-file review pins, **not** a joint candidate aggregate or freeze.

Independent peer review belongs to root. Its scope is the new early/final boundary, equivalent readset comparison and observation reference binding. No stale Oracle route retry, general API review or agent self-audit is run. Root owns disposition and R3 release.

The new private root has a preserved preparation error: the edit tool created `STATIC-MAP.py`0644 rather than0600. It is UNRUN, not chmod-repaired; this tree is not qualified for controls. No freeze/capture/test command ran. The static public appendices are generated from original AST/JSON source without importing or executing any project producer/evaluator. All runtime rows/argv/terminal/resource/manifest/audit fields remain UNRUN until an explicitly qualified batch after the shared barrier.

## Exact source-derived appendices

The following appendices enumerate the original `_FIXED`/`_TREES` sets, prefix labels, every original27 detector and every229 responsibility source pointer/checks. They describe original producer paths and source routes, not executed PASS rows.

### Exact compile prefix order
`rustc-version`, `cargo-version`, `rustfmt-version`, `clippy-version`, `cc-resolved-path`, `linker-resolved-path`, `cc-version`, `linker-version`, `regenerate-formal-lock`, `probe-metadata`, `gate-reference-lock`, `gate-reference-metadata`, `gate-fake-metadata`, `live-http-metadata`, `offline-fetch`, `fmt`, `clippy-fake`, `build-fake-binaries`, `compile-fake-tests-not-run`, `default-fake`, `live-http-compile-only`, `both-features`, `neither-feature`.

### Exact fixed outputs
| Phase | S-relative exact path | Original producer | Capture contract |
|---|---|---|---|
| A2 | `case-set.json` | `m1_a2_contracts.prepare` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `requests.jsonl` | `m1_a2_contracts.prepare` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `responses.jsonl` | `a2_contract_driver.rs::replay` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `expectation-identity.json` | `m1_a2_contracts.prepare` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `a2-regression-inputs.json` | `test_m1_a3_journal.verify_a2_inputs` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `a2-mismatches.json` | `m1_a4_suite.run_regressions` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `prior-regressions.json` | `m1_a4_suite.run_regressions` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `b1-prior-regressions.json` | `m1_b1_regression.run_prior` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `b1-a2-applicable-controls.json` | `m1_b1_prior_controls.prior_a2_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A2 | `b1-closure-controls-prior.json` | `m1_b1_closure_controls.closure_controls(prior)` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `journal-case-set.json` | `m1_a3_contracts.prepare` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `journal-requests.jsonl` | `m1_a3_contracts.prepare` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `journal-responses.jsonl` | `a3_journal_driver.rs::replay` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `journal-python-observations.json` | `m1_a3_contracts.prepare` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `a3-mismatches.json` | `m1_a4_suite.run_regressions` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `lock-controls.json` | `m1_a3_review_controls.lock_pairs` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `regeneration-controls.json` | `m1_a3_review_controls.regeneration_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `host-source-provenance.json` | `m1_a3_review_controls.regeneration_controls → m1_a3_sources.provenance` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `response-drift-controls.json` | `m1_a3_review_controls.response_drift_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `regenerated-seed-0.json` | `m1_a3_regenerate.main(seed0)` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `regenerated-seed-1.json` | `m1_a3_regenerate.main(seed1)` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `prior-regressions.json` | `m1_a4_suite.run_regressions` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A3 | `b1-prior-regressions.json` | `m1_b1_regression.run_prior` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `source-controls.json` | `m1_a4_contracts.source_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `claim-boundary-controls.json` | `m1_a4_contracts.claim_boundary_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `copy-order-controls.json` | `m1_a4_contracts.copy_order_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `repair-controls.json` | `m1_a4_contracts.repair_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `int-limit-controls.json` | `m1_a4_contracts.int_limit_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `held-commit-controls.json` | `m1_a4_contracts.held_commit_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `sql-witness-controls.json` | `m1_a4_contracts.sql_witness_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `evidence-namespace-controls.json` | `m1_a4_contracts.evidence_namespace_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `sql-call-projection-controls.json` | `m1_a4_contracts.sql_call_projection_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `install-source-controls.json` | `m1_a4_contracts.install_source_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `audit-detector-controls.json` | `m1_a4_contracts.audit_detector_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `runner-controls.json` | `m1_a4_contracts.runner_controls` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `b1-closure-controls-a4.json` | `m1_b1_closure_controls.closure_controls(a4)` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `pg-tools-before.json` | `m1_b1_pg.run_pg → fixture_policy` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `pg-tools-after.json` | `m1_b1_pg.run_pg → fixture_policy` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `pg-fixture-launch.json` | `m1_b1_fixture.AdmittedFixture.__enter__` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `pg-runtime-ownership.json` | `AdmittedFixture.__enter__ → fixture_runtime_ownership` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `b1-pg-runtime-admission.json` | `AdmittedFixture.__enter__ → register_fixture_runtime` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `b1-fixture-spawn.json` | `AdmittedFixture.__enter__` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `b1-pg-driver-admission.json` | `m1_b1_pg.run_pg → admitted_argv` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `pg-driver-policy.json` | `m1_b1_pg.run_pg → restrict_exec` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `pg-fixture-terminal.json` | `m1_a4_suite.RetainedFixture._remove_runtime` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `a4-server-log.txt` | `m1_a4_suite.A4Witness.finish` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `a4-audits.json` | `m1_b1_pg.run_pg ← Replay.audit_rows` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `a4-responses.json` | `m1_b1_pg.run_pg ← Replay.results` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `b1-a4-semantic-frames.json` | `m1_b1_pg.run_pg ← RecordingMixin.event` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `a4-install-source-inputs-before-validation.json` | `m1_b1_pg.run_pg ← Replay.install_rows/source_results` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `a4-pg-result.json` | `m1_b1_pg.run_pg` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `a4-responsibility-receipts.json` | `m1_b1_pg.run_pg → m1_a4_suite.responsibility_receipts` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `a4-sql-observations-before-validation.json` | `A4Witness.finish → write_sql_evidence (before validate)` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `a4-sql-witness.json` | `A4Witness.finish → write_sql_evidence (after validate)` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |
| A4 | `b1-a4-regressions.json` | `m1_b1_regression.run_a4` | exact original bytes/stat/xattrs, after live phase return; original producer semantic checks |

### Exact closed tree roots
| Phase | S-relative exact root | Producer family / normal completed contents |
|---|---|---|
| A2 | `b1-a2-reference-reconstruction` | original named A2 reconstruction/prior/closure domain above; membership and each captured leaf exact |
| A2 | `b1-a2-controls` | original named A2 reconstruction/prior/closure domain above; membership and each captured leaf exact |
| A2 | `b1-closure-controls-prior` | original named A2 reconstruction/prior/closure domain above; membership and each captured leaf exact |
| A3 | `journals` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A3 | `detectors` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A3 | `python-holder` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A3 | `rust-holder` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A3 | `rust-holder-digest` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A3 | `rust-holder-whitespace` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A3 | `rust-holder-false` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A3 | `required-mutant` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A3 | `response-drift` | original named A3 prepare/replay/comparator/holder/mutant domain above; membership and each captured leaf exact |
| A4 | `b1-closure-controls-a4` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `copy-order-controls` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `repair-controls` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `held-commit-controls` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `sql-witness-controls` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `evidence-namespace-controls` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `install-source-controls` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `runner-controls` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `cleanup-negative` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `bootstrap-retention-control` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `a4-detectors` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `b1-a4-detector-facade` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `pg-driver` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `clock-journal` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `claim-boundaries` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |
| A4 | `fault-held-observations` | original named A4 named control/Replay/driver domain above; membership and each captured leaf exact |

### Exact 27 detector routes
Authoritative original spec: `v25/tests/fixtures/m1_a4_cases.json`, 121779 bytes, SHA256 `df081e0a77d95873fb50e2c82e1bde4dc14231894902b70bb33e469b8445d4fd`. All detector producers are original `m1_a4_contracts.detector_controls`, emitted after actual replay/SQL and source/runner controls. Result rows bind original source reason or original runner terminal.
| Original detector ID | Actual original source route |
|---|---|
| `A4-DETECTOR-DROP_CASE` | actual replay.results / exact_case_set |
| `A4-DETECTOR-DUP_CASE` | actual replay.results / exact_case_set |
| `A4-DETECTOR-UNKNOWN_CASE` | actual replay.results / exact_case_set |
| `A4-DETECTOR-WRONG_BYTES` | actual replay.numeric_case_canary + numeric_canary / compare_numeric |
| `A4-DETECTOR-WRONG_TOKEN` | actual replay.numeric_case_canary + numeric_canary / compare_numeric |
| `A4-DETECTOR-WRONG_LOCAL_SPAN` | actual replay.numeric_case_canary + numeric_canary / compare_numeric |
| `A4-DETECTOR-WRONG_ABSOLUTE_SPAN` | actual replay.numeric_case_canary + numeric_canary / compare_numeric |
| `A4-DETECTOR-WRONG_SQLSTATE` | actual replay.numeric_case_canary + numeric_canary / compare_numeric |
| `A4-DETECTOR-RESOURCE_AS_DATA_REJECTION` | actual replay.numeric_case_canary + numeric_canary / compare_numeric |
| `A4-DETECTOR-MISSING_PROTOCOL_PROOF` | actual replay.audit_rows rows+traces / audit_idle |
| `A4-DETECTOR-FAKE_IDLE_BOOL` | actual replay.audit_rows rows+traces / audit_idle |
| `A4-DETECTOR-MISSING_DRIVER_TERMINAL` | actual replay.audit_rows rows+traces / audit_idle |
| `A4-DETECTOR-MISSING_AUDIT_PID` | actual replay.audit_rows rows+traces / audit_idle |
| `A4-DETECTOR-MISSING_SESSION_STATEMENT` | actual sql_record / validate_sql_record |
| `A4-DETECTOR-THIRD_PRODUCT_CONNECTION` | actual sql_record / validate_sql_record |
| `A4-DETECTOR-SQL_ESCAPE` | actual sql_record / validate_sql_record |
| `A4-DETECTOR-SOURCE_DRIFT` | isolated original snapshot.check (B1 exact reason adapter retained) |
| `A4-DETECTOR-COPIED_INPUT_DRIFT` | isolated workspace_copy / assert_stable |
| `A4-DETECTOR-BINARY_DRIFT` | isolated copied actual a4_driver / assert_stable |
| `A4-DETECTOR-CACHE_SOURCE_DRIFT` | isolated copy of actual dependency tree / original verify; commands unchanged and zero marker |
| `A4-DETECTOR-BUILD_SCRIPT_PREEXEC_DRIFT` | isolated copy of actual dependency tree / original verify; commands unchanged and zero marker |
| `A4-DETECTOR-MISSING_FAULT_TRACE` | actual held_commit result/request / compare_fault |
| `A4-DETECTOR-PIPE_PARTIAL_LINE_STALL` | actual runner-controls.json exact named command / groupgone + cleanup_errors |
| `A4-DETECTOR-PIPE_CLOSED_READ_STALL` | actual runner-controls.json exact named command / groupgone + cleanup_errors |
| `A4-DETECTOR-STDERR_BACKPRESSURE` | actual runner-controls.json exact named command / groupgone + cleanup_errors |
| `A4-DETECTOR-TIMEOUT_CHILD_DESCENDANT` | actual runner-controls.json exact named command / groupgone + cleanup_errors |
| `A4-DETECTOR-CLEANUP_INCOMPLETE` | actual cleanup-negative/command.json groupgone=false |

### Exact 229 responsibility source joins
Each row below uses the unmodified original `responsibility_receipts` loop and `_regression_facts_uncached(A4)` consumer. Exact source pointer, id, executor and checks are retained. Route D = actual27 detector result/file+case; P = actual permission outcomes/file+domain+cases; N = actual24672 numeric IDs plus original public I/install/source-domain checks; S = actual parent-grouped request_ids plus validated same-run SQL; R = actual parent-grouped request_ids and retained semantic frame. Every resulting receipt has exact fields `id,executor,checks,evidence,status`, with status `PASS_EXECUTED` required **only after actual execution**. All current dynamic rows are U.
| Source /cases/i | Exact original ID | executor | exact checks | producer evidence route |
|---|---|---|---|---|
| 0 | `A4-DB-TWO_ORIGINAL_LOGINS` | `sql_witness` | `two_original_logins`, `complete_pg_log`, `all_opened_pid_pairs` | S |
| 1 | `A4-DB-SESSION_USER_PID` | `sql_witness` | `session_user_pid`, `complete_pg_log`, `all_opened_pid_pairs` | S |
| 2 | `A4-DB-SESSION_FIVE_EXACT_ORDER` | `sql_witness` | `session_five_exact_order`, `complete_pg_log`, `all_opened_pid_pairs` | S |
| 3 | `A4-DB-NO_SET_ROLE` | `sql_witness` | `no_set_role`, `complete_pg_log`, `all_opened_pid_pairs` | S |
| 4 | `A4-DB-NO_THIRD_PRODUCT_CONNECTION` | `sql_witness` | `no_third_product_connection`, `complete_pg_log`, `all_opened_pid_pairs` | S |
| 5 | `A4-DB-CORE_EXACT_11` | `sql_witness` | `core_exact_11`, `complete_pg_log`, `all_opened_pid_pairs` | S |
| 6 | `A4-DB-NO_PRIVATE_TABLE_OR_SQL_ESCAPE` | `sql_witness` | `no_private_table_or_sql_escape`, `complete_pg_log`, `all_opened_pid_pairs` | S |
| 7 | `A4-DB-READER_CLOCK_SAME_SELECT` | `sql_witness` | `reader_clock_same_select`, `complete_pg_log`, `all_opened_pid_pairs` | S |
| 8 | `A4-READER-HOST_SCOPES-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 9 | `A4-READER-HOST_SCOPES-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 10 | `A4-READER-HOST_SCOPES-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 11 | `A4-READER-HOST_SCOPES-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 12 | `A4-READER-HOST_SCOPES-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 13 | `A4-READER-HOST_RUNS-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 14 | `A4-READER-HOST_RUNS-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 15 | `A4-READER-HOST_RUNS-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 16 | `A4-READER-HOST_RUNS-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 17 | `A4-READER-HOST_RUNS-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 18 | `A4-READER-HOST_EFFECTS-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 19 | `A4-READER-HOST_EFFECTS-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 20 | `A4-READER-HOST_EFFECTS-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 21 | `A4-READER-HOST_EFFECTS-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 22 | `A4-READER-HOST_EFFECTS-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 23 | `A4-READER-HOST_RUN_EFFECTS-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 24 | `A4-READER-HOST_RUN_EFFECTS-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 25 | `A4-READER-HOST_RUN_EFFECTS-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 26 | `A4-READER-HOST_RUN_EFFECTS-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 27 | `A4-READER-HOST_RUN_EFFECTS-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 28 | `A4-READER-HOST_EFFECT-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 29 | `A4-READER-HOST_EFFECT-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 30 | `A4-READER-HOST_EFFECT-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 31 | `A4-READER-HOST_EFFECT-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 32 | `A4-READER-HOST_EFFECT-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 33 | `A4-READER-HOST_SCOPE_INSTALLS-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 34 | `A4-READER-HOST_SCOPE_INSTALLS-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 35 | `A4-READER-HOST_SCOPE_INSTALLS-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 36 | `A4-READER-HOST_SCOPE_INSTALLS-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 37 | `A4-READER-HOST_SCOPE_INSTALLS-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 38 | `A4-READER-HOST_INSTALL_FIBERS-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 39 | `A4-READER-HOST_INSTALL_FIBERS-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 40 | `A4-READER-HOST_INSTALL_FIBERS-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 41 | `A4-READER-HOST_INSTALL_FIBERS-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 42 | `A4-READER-HOST_INSTALL_FIBERS-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 43 | `A4-READER-HOST_RUN_PINS-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 44 | `A4-READER-HOST_RUN_PINS-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 45 | `A4-READER-HOST_RUN_PINS-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 46 | `A4-READER-HOST_RUN_PINS-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 47 | `A4-READER-HOST_RUN_PINS-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 48 | `A4-READER-HOST_REQUEST-DEFAULTS` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 49 | `A4-READER-HOST_REQUEST-ARG_ORDER` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 50 | `A4-READER-HOST_REQUEST-DOMAIN_OR_EMPTY` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 51 | `A4-READER-HOST_REQUEST-CONTROL_ROUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 52 | `A4-READER-HOST_REQUEST-SERVICE_R15_EXECUTE` | `reader` | `raw_reference`, `python_reference`, `reader_time`, `original_login`, `commit_idle`, `sql_parameters` | R |
| 53 | `A4-DB-PAGINATION_AFTER_CURSOR_EMPTY_TAIL` | `reader` | `raw_reference`, `original_sqlstate`, `rollback_idle`, `no_narrowing` | R |
| 54 | `A4-DB-LIMIT_ZERO_NEGATIVE_NULL` | `reader` | `raw_reference`, `original_sqlstate`, `rollback_idle`, `no_narrowing` | R |
| 55 | `A4-DB-LIMIT_64_65_CLAMP` | `reader` | `raw_reference`, `original_sqlstate`, `rollback_idle`, `no_narrowing` | R |
| 56 | `A4-DB-INT4_OVERFLOW_SQLSTATE` | `reader` | `raw_reference`, `original_sqlstate`, `rollback_idle`, `no_narrowing` | R |
| 57 | `A4-DB-UUID_ALL_FROZEN_FORMS` | `reader` | `raw_reference`, `original_sqlstate`, `rollback_idle`, `no_narrowing` | R |
| 58 | `A4-DB-TIMESTAMP_INPUT_POSTGRES_SEMANTICS` | `reader` | `raw_reference`, `original_sqlstate`, `rollback_idle`, `no_narrowing` | R |
| 59 | `A4-DB-DENIED_LOGIN_PRIVATE_TABLE` | `permissions` | `fixture_original_login`, `fixed_denied_sql`, `42501`, `rollback` | P |
| 60 | `A4-DB-SERVICE_DOMAIN_WRITE_PERMISSION_NEGATIVE` | `permissions` | `fixture_original_login`, `fixed_denied_sql`, `42501`, `rollback` | P |
| 61 | `A4-TX-CONTROL-NORMAL_COMMIT` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 62 | `A4-TX-CONTROL-DOMAIN_ERROR_COMMIT` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 63 | `A4-TX-CONTROL-COMMIT_RFQ_HELD_PENDING` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 64 | `A4-TX-CONTROL-SQL_ERROR_BEFORE_RFQ` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 65 | `A4-TX-CONTROL-ROLLBACK_RFQ_HELD_PENDING` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 66 | `A4-TX-CONTROL-SQL_ERROR_ROLLBACK_IDLE` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 67 | `A4-TX-CONTROL-UNCLOSED_TX_STALE_CHECKPOINT` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 68 | `A4-TX-CONTROL-COMMIT_REPLY_LOST` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 69 | `A4-TX-CONTROL-ROLLBACK_FAILURE` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 70 | `A4-TX-CONTROL-DRIVER_ERR` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 71 | `A4-TX-CONTROL-DRIVER_OK_UNEXPECTED` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 72 | `A4-TX-CONTROL-DRIVER_ABORT_BEFORE_FIRST_POLL` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 73 | `A4-TX-CONTROL-DRIVER_ABORT_ACTIVE` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 74 | `A4-TX-CONTROL-DRIVER_PANIC` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 75 | `A4-TX-CONTROL-DRIVER_UNKNOWN_DROP` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 76 | `A4-TX-CONTROL-CANCEL_BEGIN` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 77 | `A4-TX-CONTROL-CANCEL_QUERY` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 78 | `A4-TX-CONTROL-CANCEL_COMMIT` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 79 | `A4-TX-CONTROL-CANCEL_ROLLBACK` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 80 | `A4-TX-CONTROL-CANCEL_DRAINED_AND_CLEANED_STILL_POISONED` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 81 | `A4-TX-SERVICE-NORMAL_COMMIT` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 82 | `A4-TX-SERVICE-DOMAIN_ERROR_COMMIT` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 83 | `A4-TX-SERVICE-COMMIT_RFQ_HELD_PENDING` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 84 | `A4-TX-SERVICE-SQL_ERROR_BEFORE_RFQ` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 85 | `A4-TX-SERVICE-ROLLBACK_RFQ_HELD_PENDING` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 86 | `A4-TX-SERVICE-SQL_ERROR_ROLLBACK_IDLE` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 87 | `A4-TX-SERVICE-UNCLOSED_TX_STALE_CHECKPOINT` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 88 | `A4-TX-SERVICE-COMMIT_REPLY_LOST` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 89 | `A4-TX-SERVICE-ROLLBACK_FAILURE` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 90 | `A4-TX-SERVICE-DRIVER_ERR` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 91 | `A4-TX-SERVICE-DRIVER_OK_UNEXPECTED` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 92 | `A4-TX-SERVICE-DRIVER_ABORT_BEFORE_FIRST_POLL` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 93 | `A4-TX-SERVICE-DRIVER_ABORT_ACTIVE` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 94 | `A4-TX-SERVICE-DRIVER_PANIC` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 95 | `A4-TX-SERVICE-DRIVER_UNKNOWN_DROP` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 96 | `A4-TX-SERVICE-CANCEL_BEGIN` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 97 | `A4-TX-SERVICE-CANCEL_QUERY` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 98 | `A4-TX-SERVICE-CANCEL_COMMIT` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 99 | `A4-TX-SERVICE-CANCEL_ROLLBACK` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 100 | `A4-TX-SERVICE-CANCEL_DRAINED_AND_CLEANED_STILL_POISONED` | `transaction` | `future_consumed`, `delivered_rfq`, `driver_terminal`, `checkpoint`, `independent_audit`, `zero_io_if_unknown` | R |
| 101 | `A4-PROTOCOL-FRAGMENT_HEADER_EACH_BYTE` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 102 | `A4-PROTOCOL-FRAGMENT_BODY_EACH_BYTE` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 103 | `A4-PROTOCOL-COALESCED_FRAMES` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 104 | `A4-PROTOCOL-Z_I` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 105 | `A4-PROTOCOL-Z_T_REJECT` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 106 | `A4-PROTOCOL-Z_E_REJECT` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 107 | `A4-PROTOCOL-Z_UNKNOWN_STATUS` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 108 | `A4-PROTOCOL-Z_BAD_LENGTH` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 109 | `A4-PROTOCOL-FRAME_LENGTH_LT4` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 110 | `A4-PROTOCOL-FRAME_LENGTH_OVERFLOW` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 111 | `A4-PROTOCOL-EOF_HEADER` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 112 | `A4-PROTOCOL-EOF_BODY` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 113 | `A4-PROTOCOL-ERROR_RESPONSE_E_BEFORE_Z` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 114 | `A4-PROTOCOL-NOTICE_NOT_PROOF` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 115 | `A4-PROTOCOL-STALE_I_PRIOR_OPERATION` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 116 | `A4-PROTOCOL-EXTRA_RFQ_CHECKPOINT_DRIFT` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 117 | `A4-PROTOCOL-DELIVERY_NOT_CONSUMPTION` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 118 | `A4-PROTOCOL-DRIVER_CHANNEL_CLOSED` | `protocol` | `real_driver_stream`, `parser_local_pair`, `fault_reached`, `audit`, `bounded_close` | R |
| 119 | `A4-RPC-ORIGINAL_TOKEN_SETTLE` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 120 | `A4-RPC-TOKEN_CHANGED_ZERO_OLD_SETTLE` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 121 | `A4-RPC-STALE_CLAIM_DOMAIN_ERROR` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 122 | `A4-RPC-CLAIM_LEASE_INT_BOOL_NEGATIVE` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 123 | `A4-RPC-RECOVER_DEFAULT16_ORIGINAL_KEY` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 124 | `A4-RPC-RECOVER_APPLIED0` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 125 | `A4-RPC-RECOVER_APPLIED16` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 126 | `A4-RPC-RECOVER_HAS_MORE` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 127 | `A4-RPC-RECOVER_MANUAL_ONLY` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 128 | `A4-RPC-RECOVER_DOMAIN_ERROR` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 129 | `A4-RPC-RECOVER_MALFORMED` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 130 | `A4-RPC-RECOVER_DUP_EFFECT` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 131 | `A4-RPC-COMMIT_UNCERTAIN_NO_NEW_KEY` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 132 | `A4-RPC-SQLSTATE_PRESERVED` | `rpc_fixture` | `fixed_template`, `original_key_token`, `typed_recovery`, `domain_commit`, `sqlstate`, `zero_unknown_io` | R |
| 133 | `A4-CLOCK-WALL_MINUS24H` | `clock_math` | `signed_us`, `wall_independent`, `checked_arithmetic` | R |
| 134 | `A4-CLOCK-WALL_PLUS24H` | `clock_math` | `signed_us`, `wall_independent`, `checked_arithmetic` | R |
| 135 | `A4-CLOCK-FULL_RTT_INCLUDES_COMMIT` | `clock` | `same_select`, `full_rpc_through_idle`, `real_journal_fsync`, `monotonic_cost`, `final_guard`, `io_boundary_audit_ack` | R |
| 136 | `A4-CLOCK-FULL_RTT_INCLUDES_IDLE_ACK` | `clock` | `same_select`, `full_rpc_through_idle`, `real_journal_fsync`, `monotonic_cost`, `final_guard`, `io_boundary_audit_ack` | R |
| 137 | `A4-CLOCK-WAIT_DECREASE_ONLY` | `clock` | `same_select`, `full_rpc_through_idle`, `real_journal_fsync`, `monotonic_cost`, `final_guard`, `io_boundary_audit_ack` | R |
| 138 | `A4-CLOCK-PREFLIGHT_COST` | `clock` | `same_select`, `full_rpc_through_idle`, `real_journal_fsync`, `monotonic_cost`, `final_guard`, `io_boundary_audit_ack` | R |
| 139 | `A4-CLOCK-JOURNAL_FSYNC_COST` | `clock` | `same_select`, `full_rpc_through_idle`, `real_journal_fsync`, `monotonic_cost`, `final_guard`, `io_boundary_audit_ack` | R |
| 140 | `A4-CLOCK-QUEUE_COST` | `clock` | `same_select`, `full_rpc_through_idle`, `real_journal_fsync`, `monotonic_cost`, `final_guard`, `io_boundary_audit_ack` | R |
| 141 | `A4-CLOCK-NEGATIVE_LEASE_DELTA_CLAMP` | `clock_math` | `signed_us`, `wall_independent`, `checked_arithmetic` | R |
| 142 | `A4-CLOCK-SIGNED_CROSS_EPOCH_DIFF` | `clock_math` | `signed_us`, `wall_independent`, `checked_arithmetic` | R |
| 143 | `A4-CLOCK-TIMESTAMP_INVALID` | `clock_math` | `invalid_time_zero_io` | R |
| 144 | `A4-CLOCK-TIMESTAMP_NAIVE_OR_INFINITY` | `clock_math` | `invalid_time_zero_io` | R |
| 145 | `A4-CLOCK-MONOTONIC_RECEIVE_BEFORE_START` | `clock_math` | `stable_clock_error`, `zero_io` | R |
| 146 | `A4-CLOCK-MONOTONIC_DISPATCH_BEFORE_RECEIVE` | `clock_math` | `stable_clock_error`, `zero_io` | R |
| 147 | `A4-CLOCK-MICRO_OVERFLOW` | `clock_math` | `signed_us`, `wall_independent`, `checked_arithmetic` | R |
| 148 | `A4-CLOCK-SUBMICRO_CONSERVATIVE` | `clock_math` | `signed_us`, `wall_independent`, `checked_arithmetic` | R |
| 149 | `A4-CLOCK-OLD_EPOCH_RESTART` | `clock_math` | `stable_clock_error`, `zero_io` | R |
| 150 | `A4-CLOCK-EFFECT_MISMATCH` | `clock_math` | `stable_clock_error`, `zero_io` | R |
| 151 | `A4-CLOCK-TOKEN_ATTEMPT_CHANGED` | `clock_math` | `stable_clock_error`, `zero_io` | R |
| 152 | `A4-CLOCK-TOKEN_FENCE_CHANGED` | `clock_math` | `stable_clock_error`, `zero_io` | R |
| 153 | `A4-CLOCK-TOKEN_OWNER_CHANGED` | `clock_math` | `stable_clock_error`, `zero_io` | R |
| 154 | `A4-CLOCK-READER_QUALIFICATION_STALE` | `clock_math` | `stable_clock_error`, `zero_io` | R |
| 155 | `A4-CLOCK-READER_NOT_CLAIMED` | `clock` | `same_select`, `full_rpc_through_idle`, `real_journal_fsync`, `monotonic_cost`, `final_guard`, `io_boundary_audit_ack` | R |
| 156 | `A4-CLOCK-NO_FIXED_TTL_SUBSTITUTION` | `clock_math` | `signed_us`, `wall_independent`, `checked_arithmetic` | R |
| 157 | `A4-CLOCK-SPAWN_FINAL_GUARD_NO_INTERVENING_ADMISSION` | `clock` | `same_select`, `full_rpc_through_idle`, `real_journal_fsync`, `monotonic_cost`, `final_guard`, `io_boundary_audit_ack` | R |
| 158 | `A4-LEASE-SINGLE_RESUME-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 159 | `A4-LEASE-SINGLE_RESUME-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 160 | `A4-LEASE-SINGLE_RESUME-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 161 | `A4-LEASE-FAIR_RESUME-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 162 | `A4-LEASE-FAIR_RESUME-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 163 | `A4-LEASE-FAIR_RESUME-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 164 | `A4-LEASE-PREPARE_MODEL-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 165 | `A4-LEASE-PREPARE_MODEL-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 166 | `A4-LEASE-PREPARE_MODEL-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 167 | `A4-LEASE-LEASE_OK-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 168 | `A4-LEASE-LEASE_OK-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 169 | `A4-LEASE-LEASE_OK-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 170 | `A4-LEASE-TOOL_V1_INVOKE-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 171 | `A4-LEASE-TOOL_V1_INVOKE-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 172 | `A4-LEASE-TOOL_V1_INVOKE-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 173 | `A4-LEASE-TOOL_V2_INVOKE-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 174 | `A4-LEASE-TOOL_V2_INVOKE-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 175 | `A4-LEASE-TOOL_V2_INVOKE-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 176 | `A4-LEASE-HOST_PREPARE-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 177 | `A4-LEASE-HOST_PREPARE-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 178 | `A4-LEASE-HOST_PREPARE-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 179 | `A4-LEASE-HOST_RELEASE-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 180 | `A4-LEASE-HOST_RELEASE-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 181 | `A4-LEASE-HOST_RELEASE-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 182 | `A4-LEASE-INSPECT_RESOURCE-MINUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 183 | `A4-LEASE-INSPECT_RESOURCE-EQUAL` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 184 | `A4-LEASE-INSPECT_RESOURCE-PLUS1` | `clock_math` | `signed_us`, `path_operator`, `no_io_below_boundary` | R |
| 185 | `A4-LEASE-FRACTIONAL_TIMEOUT_TRUNC_VS_CEIL` | `clock_math` | `python_source_formula`, `binary64_bits`, `distinct_claim_domain` | R |
| 186 | `A4-LEASE-NONMODEL_RESUME_REQUIRED_ZERO` | `clock_math` | `python_source_formula`, `binary64_bits`, `distinct_claim_domain` | R |
| 187 | `A4-LEASE-MODEL_CLAIM_CEIL_SECONDS_PLUS60_CAP300000` | `clock_math` | `python_source_formula`, `binary64_bits`, `distinct_claim_domain` | R |
| 188 | `A4-LEASE-MODEL_NOADAPTER_DEFAULT30000` | `clock_math` | `python_source_formula`, `binary64_bits`, `distinct_claim_domain` | R |
| 189 | `A4-LEASE-TOOL_TIMEOUT_PLUS5000` | `clock_math` | `python_source_formula`, `binary64_bits`, `distinct_claim_domain` | R |
| 190 | `A4-PGNUM-FROM_SQL_RAW_VERSION` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 191 | `A4-PGNUM-SAME_ROW_ENVELOPE_AND_SNAPSHOT` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 192 | `A4-PGNUM-DESCRIPTOR_TOKEN_LOCAL_ABSOLUTE_SPANS` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 193 | `A4-PGNUM-SEMANTIC_VIEW_FROM_RETURNED_BYTES` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 194 | `A4-PGNUM-SOURCE_MISSING` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 195 | `A4-PGNUM-WRONG_VERSION` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 196 | `A4-PGNUM-TRUNCATED_JSONB` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 197 | `A4-PGNUM-FAKE_RAW_FROM_VALUE` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 198 | `A4-PGNUM-SQLSTATE_RESOURCE_SEPARATE` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 199 | `A4-PGNUM-ACTUAL_INSTALL_FIVE_FIELDS` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 200 | `A4-PGNUM-PUBLIC_INSTALL_LIFECYCLES` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 201 | `A4-PGNUM-READER_APPROVAL_INDEPENDENT_A_NO_P_TO_A` | `pgnum_sources` | `actual_fromsql`, `frozen_24672`, `actual_install_i`, `independent_descriptor_text`, `no_p_to_a` | N |
| 202 | `A4-DETECTOR-DROP_CASE` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 203 | `A4-DETECTOR-DUP_CASE` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 204 | `A4-DETECTOR-UNKNOWN_CASE` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 205 | `A4-DETECTOR-WRONG_BYTES` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 206 | `A4-DETECTOR-WRONG_TOKEN` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 207 | `A4-DETECTOR-WRONG_LOCAL_SPAN` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 208 | `A4-DETECTOR-WRONG_ABSOLUTE_SPAN` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 209 | `A4-DETECTOR-WRONG_SQLSTATE` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 210 | `A4-DETECTOR-RESOURCE_AS_DATA_REJECTION` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 211 | `A4-DETECTOR-MISSING_PROTOCOL_PROOF` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 212 | `A4-DETECTOR-FAKE_IDLE_BOOL` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 213 | `A4-DETECTOR-MISSING_DRIVER_TERMINAL` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 214 | `A4-DETECTOR-MISSING_AUDIT_PID` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 215 | `A4-DETECTOR-MISSING_SESSION_STATEMENT` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 216 | `A4-DETECTOR-THIRD_PRODUCT_CONNECTION` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 217 | `A4-DETECTOR-SQL_ESCAPE` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 218 | `A4-DETECTOR-SOURCE_DRIFT` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 219 | `A4-DETECTOR-COPIED_INPUT_DRIFT` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 220 | `A4-DETECTOR-BINARY_DRIFT` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 221 | `A4-DETECTOR-CACHE_SOURCE_DRIFT` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 222 | `A4-DETECTOR-BUILD_SCRIPT_PREEXEC_DRIFT` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 223 | `A4-DETECTOR-MISSING_FAULT_TRACE` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 224 | `A4-DETECTOR-PIPE_PARTIAL_LINE_STALL` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 225 | `A4-DETECTOR-PIPE_CLOSED_READ_STALL` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 226 | `A4-DETECTOR-STDERR_BACKPRESSURE` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 227 | `A4-DETECTOR-TIMEOUT_CHILD_DESCENDANT` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
| 228 | `A4-DETECTOR-CLEANUP_INCOMPLETE` | `detector` | `positive_before_negative`, `exact_reason`, `owned_cleanup`, `retained_failure` | D |
