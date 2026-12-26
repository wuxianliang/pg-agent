# v25 M1 B1 joint repair r3 — P/Q lifecycle plan

2026-11-13. **REVISED AFTER DESIGN; authorized for P implementation; B1 UNVERIFIED / M1 INCOMPLETE.** Root has read the independent design critique and incorporated its mandatory corrections in §9 and the affected sections below. User-authorized implementation and controls proceed without routine approval cards. This document revision itself runs no runtime/gate/PG/provider and performs no Git write. Original technical acceptance and Git completion gates remain.

## 0. Immutable inputs and evidence pins

| Item | Pin |
|---|---|
| Worktree / branch / HEAD | `rp-worktree-v25-m0-baseline-68610da6-7baf963d` / `v25/m0-baseline` / `324ca7396b7f72ce5de8555766162bed618a630f` |
| Current source | 749 files, exactly `e14a181bff6316ab9fff597a9f0b80fe8fdeeb2c3884eea8286b35bf0fdcc631` (root-verified; equal to prefix-03 frozen aggregate) |
| Prefix-03 failure | 266 commands completed (23 compile); 267 `a2-full-224813` not started; A3 journals 0..28 only; no final A3 input; owned `2306867200 B`; worker `2265481216 B`; inner peak `473415680 B` |
| Two-lane export | `prompt-exports/oracle-plan-2026-11-13-150357-new-chat-83319f-3014.md`, 814 lines, SHA `cf3e8cc3489d60587e59dc2ed41da0381295bebb8882b71c3c92be4679958c02` |
| r2 plan / prefix-03 follow-up | 376 lines / SHA `f4be49761b67ac923e0bdf5a53fe7c8b517c94e8bcb76b90bf33a7dd1d886ad9`; 54 lines / SHA `34c153b9f72cc72b3432bbd2d9dcc9f9e5cb826891dc471a68c6922d397aeff4` |
| Diagnosis / archive | `DIAGNOSIS.md` `3a28efe9…`; archive 568715359 B / `78e865eb…`; receipt `cf7565ac…`; restore index `14a1188a…` |
| Space | free `14238683136 B` (13.2608 GiB); 13 GiB gate `13958643712 B`; margin `280039424 B` (~267 MiB) |

Lanes completed: **L1** `new-chat-83319F` (`claude-opus-5-5`) and **L2** `new-chat-oracle-2-A6D0C8` (`gpt-6.1-sol-xhigh`). L2’s export contains an interrupted first copy ending at line 510 and a complete restarted answer at lines 512–813; only the complete restarted text is inventoried. No material claim is taken from the truncated fragment.

The archive removed eight historical candidate/checks-target directories; raw proof, Cargo homes and controls are retained. Root independently checked the archive and manifest SHA. Restored files get fresh inode/ctime; historical identity is not continued. The measured free space is currently above the gate, but runtime must still preflight with every mandatory input and the new spill reserve before the fresh freeze; no archive restore is part of P.

## 1. Joint diagnosis

- The failure is bounded to the A3 `prepare` window: the original A2 producer and `verify_a2_inputs` completed, A3 generated journals 0..28, and the next case input was never written. This is a progress boundary, not an allocation attribution.
- At that moment the worker still held the 224,813-entry `a2.expected` map; A3 `prepare` had loaded the 78,354,039-byte fixture, held `document`/`requests`/observations, and was still inside the original producer. Releasing only `requests`/`coverage` did not remove the expected map.
- The formal frame also retains `matrix`/`case_proofs`/`native_proofs`/`receipts`; builder retains command metadata. The “~611 MB baseline” is a sample/estimate, not a portable constant. Do not add or subtract it from prefix-03 RSS.
- No heap/census/abort stack exists. Allocator-arena retention, cyclic garbage, A3 object expansion and formal-root size remain **unresolved contributors**. Inner-command peak (473 MB) cannot exonerate the worker heap.
- Therefore P removes the *known generation overlap* (first expected vs A3 document; restored inputs vs commands/controls), not a proven allocator mechanism. Q removes the formal roots only after a clean P resource failure. Neither is a PASS claim until a fresh 278 prefix reaches the original diagnostic stop and the full qualification chain succeeds.

## 2. Claim inventory

Disposition is design acceptance only, never runtime acceptance. `L1+L2` marks exact-duplicate material claims; single-lane items are kept separate.

| ID | Lane | Material claim | Checked evidence | Disposition |
|---|---|---|---|---|
| C01 | L1+L2 | Prefix-03 completed 266 commands (23 compile), 267 had no intent; A3 journals 0..28; owned/worker over 2 GiB; native cleanup GONE/reaped/errors[] but owner postflight failed; audit exit0 is failure evidence only; no PG is not success handover | `CLOSED-FAILURE-DELIVERY.json`, `INDEPENDENT-FAILURE-AUDIT.json`, heartbeat 004976, `DIAGNOSIS.md` | accepted |
| C02 | L1+L2 | No unique object/allocator/cycle attribution; journals and the 200 B index-29 input cannot locate the allocation | diagnosis; no heap/census/stack | accepted |
| C03 | L1+L2 | `Cases` keeps `expected` until first compare; A3 `prepare` parses the whole fixture and holds document/requests/observations; formal frame holds four roots | `m1_a2_contracts.py:169-208`; `m1_a3_contracts.py:268-287`; `m1_b1_regression.py:21-26`; `m1_b1_suite.py:423-426` | accepted (static) |
| C04 | L1 (L2 overlap) | L1 estimates A2 prepare ~45 s and spill ≤1 GiB; both cite prior ~46 s, fixture 78 MB, response 160 MB, baseline ~611 MB | fixture `78354039 B`; response `159603235 B`; others sample/estimate | unresolved; not used for headroom or arithmetic |
| C05 | L1 (L2 overlap) | Peak windows W-a..W-j: A2 prep, A3 prep, commands, A2/A3 compares, controls, `file_identity`, regeneration/cargo, second prepare, prior evaluator, A4/late | call chain; W-i has no supplied source; late W-j is FULL-only | accepted inventory; exact peaks unresolved |
| C06 | L1+L2 | A single `gc.collect(2)` cannot release live expected/document/formal roots; acyclic JSON objects are already refcount-released | CPython semantics; source has no cycle evidence | accepted mechanism; not a primary fix |
| C07 | L1+L2 | P changes only `_b1_prior_glue`, calls every original producer/comparator/control directly, adds no wrapper, keeps `run_prior` and the second independent prepare | `m1_b1_regression.py:12-51`; `m1_b1_phase_facts.py:1010-1026` | accepted |
| C08 | L1+L2 | Spill the first-round expected as exact canonical JSON bytes (no newline), SHA `c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849`, count 224813; publish before release; no existing artifact holds it and a third prepare is not allowed | `test_m1_a3_journal.py:22-25`; `common.py:86-89`; `m1_a2_contracts.py:591-607` (`case-set` has only per-target SHA; identity has only total) | accepted |
| C09 | L2 | Streaming canonical encoding can reproduce `canonical()` byte-for-byte without building the full byte string | `common.canonical` is `json.dumps(ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)` | accepted, gated by byte-equality control |
| C10 | L1 | Use `store.write(raw=True)` or `private_file_excl` for the spill; if scan rejects or store retains, bypass the store | `common.py:139-147,186-196,204-228`: both scan and JSON-decode a `{`/`[` payload | rejected as stated; full-payload parsing defeats the release |
| C11 | L2 | Private partial, fsync, exclusive publish, and secret scan before release | same source; complete raw scan and original-value scan required | accepted with §3.2/§9; exact existing policy, no 64 KiB substitute |
| C12 | L1 | A3 document may be restored from the frozen `m1_a3_cases.json` fixture | `m1_a3_contracts.py:268` parses it as input, but `:286` writes the fresh producer artifact; evaluator reads `journal-case-set.json` | rejected |
| C13 | L2 | Restore A3 document/requests from the fresh `journal-case-set.json`/`journal-requests.jsonl` written by the original prepare | `m1_a3_contracts.py:286-287`; `m1_b1_phase_facts.py:569`; `m1_b1_resolutions.py:103` | accepted |
| C14 | L2 | Restored A3 objects preserve value behavior; no cross-object alias is required | `compare` zips by order; controls index by id; `check`’s `fault_spec is spec['faults'][-1]` stays within one parsed spec | accepted, gated by alias control |
| C15 | L2 | Add G1/G2/G3 full GCs at release boundaries | no cycle/allocator measurement; no proof of RSS return | rejected for P |
| C16 | L1 | Fallbacks F-C pressure relief, F-B prepare in an owned child, F-A case-phase handoff, and the W3A window→F mapping | no measurement; F-B changes process/profile/ownership; F-A overlaps Q; P changes the window boundaries | rejected as separate P fallbacks |
| C17 | L2 | Q: one-graph checkpoint of four formal roots, pickle protocol 5 + gzip 1, restricted restoration, late reload | `m1_b1_suite.py:424-435`; type audit not yet performed | accepted conditional; benefit unproven |
| C18 | L1 | Synthetic 30 s arm/A-B as a required decision gate before the real prefix | 30 s wall vs ~46 s prior; measurement preflight blocked; L2 also rejects it | rejected |
| C19 | L1+L2 | Use a genuine fresh 278-command production prefix (23 compile included), stop after prior before A4/PG, explicit AFTER, exit 2 | r2 §6.1; user direction; original path | accepted |
| C20 | L1 | Per-window marker files with monotonic time and shallow counts; no RSS/IPC | original ledger/terminal schema; no sampler change | accepted; chosen marker shape |
| C21 | L2 | `b1-prior-lifetimes.jsonl` event log with GC counts | same evidence need; GC counts not needed after C15 | rejected as duplicate shape |
| C22 | L1+L2 | Any source edit creates a new aggregate; old prefix/FULL/seals/controls are not transferable; R4 is re-run on the candidate | `candidate_key`/source identity; r2 §3.3 | accepted |
| C23 | L1+L2 | Counts/budgets stay: 284 commands, 6634 requests, 607 obligations, 6679 assertions, 30 golden, 3 mutants, 6 overlays; A2 224813; A3 762+3 locks; H42 42+4 integer env; A4 24672/27/229; 278 prior seal vs 284 late | r2 §6.3; phase facts prefix semantics | accepted |
| C24 | L1+L2 | Archive only closed/recoverable intermediates; verify members; no inode/ctime continuation; 13 GiB + inputs preflight | `RECEIPT.json`, `RESTORE-INDEX.json`; free `14238683136 B` | accepted; runtime preflight is authoritative |
| C25 | L1 | Spill size, platform arena behavior, and `EvidenceStore` retention remain uncertain | `common.py`; CPython/macOS version not read | unresolved; P design does not rely on arena return |
| C26 | L1+L2 | Extra batch artifacts must not enter evaluator/readset/terminal schemas unless explicitly permitted | `_FIXED`/`_TREES`/`_capture` in `m1_b1_phase_facts.py`; evaluator reads named files | accepted, with audit checklist |
| C27 | L1+L2 | Failure is fail-closed: `ContractError`, original cleanup, retained partial, no success receipt | `execute_prior`/`fail_phase`; r2 §5.4 | accepted |
| C28 | L1+L2 | Spill/A3 restore/multi-boundary release is a new B1 lifecycle scope, not old r2 routine authorization | r2 §3.1/§7; user authorization after design | accepted for this r3; root revision only |
| C29 | L1+L2 | `run_prior`/`run_a4` bytes are R4-pinned; do not change them; rebind only by exact new receipt if candidate-bound | r2 §3.3; current functions unchanged | accepted; P leaves both functions byte-identical |
| C30 | L1+L2 | Q failure or any later FULL failure stops B1; no unchanged retry, no third candidate, no cross-batch PASS | r2 §6/§8; prefix-03 history | accepted; Q trigger is P fresh-prefix clean resource failure only |

## 3. Primary candidate P — expected spill plus fresh-artifact A3 recovery

### 3.1 Exact order

Only `v25/harness/m1_b1_regression.py::_b1_prior_glue` changes, with private helpers and imports. “Original” means same function, arguments, order and return shape.

| Step | Action | Live large objects after the step |
|---|---|---|
| 1 | original `prepare_a2(store)` → original `verify_a2_inputs(a2, request2, store)` | A2 full |
| 2 | `_spill_expected(a2.expected, store)`; verify count/SHA/pin; then `a2.expected={}; a2.requests=[]; a2.coverage=[]`; delete temporary refs; marker `01-a2-released` | none |
| 3 | original `prepare(store)`; capture fresh `journal-case-set.json` and `journal-requests.jsonl` pins; validate 762/required_ids/lock_cases; release `document`/`requests`; marker `02-a3-released` | none |
| 4 | original `request_identity`/`bind_input(request2/request3)`, `replay_files`/`a3_files`, both original commands, original `finally`; markers `03-commands-done` | none (parent) |
| 5 | original `bind_input(response2/response3)`; `_restore_expected(pin)` + `_restore_jsonl(request2, 224813)`; verify request-id set equals expected keys; original `compare_a2(a2,response2)`; retain `mismatch2`; clear A2 fields; marker `04-a2-compared` | A2 restored only during compare |
| 6 | `_restore_a3_document(pin)` + `_restore_jsonl(request3, 762)`; verify ids/order/paths; original `compare(document,requests,response3)`; write `a2-mismatches.json` then `a3-mismatches.json`; original single `require(not mismatch2 and not mismatch3)`; original `file_identity(response2)`/`A2_RESPONSE`; original 762 check; original `comparator_controls(...)`; then release document/requests; marker `05-a3-controls-done` | A3 only during compare/controls |
| 7 | original `python_holder_pair`, `regeneration_controls`, `response_drift_controls`, `lock_pairs` in original order | none |
| 8 | `_restore_a3_document(same pin)` for original `host_required_mutation(builder,document)`; release document; original `prior-regressions.json` and original return | A3 only during host mutant |
| 9 | return to unchanged `run_prior`: original `prior_a2_controls`, source stability, second independent `prepare`/`compare`/`expectations.json` | A2 rebuilt by the original second producer |

No new `builder.command`; the seal remains 278. No original mismatch, failure reason, control, command label, argv/env or `finally` cleanup is changed.

### 3.2 Private writer, scan and pin identity

`canonical()` is CPython `json.dumps(ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)` (`common.py:86-89`). Implement `_canonical_chunks(value)` with `json.JSONEncoder(...).iterencode(value)`; concatenated UTF-8 chunks must equal `canonical(value)`.

`_spill_expected(expected, store)`:

1. Call `scan_secrets(expected)` once on the in-memory value. This is the same recursive scan `EvidenceStore.write` performs; no payload copy. If it raises `SecretDetected`, fail the candidate before any release and poison the store.
2. Stream exact canonical chunks to a private `O_EXCL|O_NOFOLLOW` partial, mode `0600`, checking all writes and hashing bytes. After flush/fsync/close, scan the COMPLETE regular file through a read-only mmap using the ORIGINAL `_SECRET_PATTERNS` and `_RAW_SECRET_KEY` with unchanged flags; never `scan_secrets(mmap)` or `bytes(mmap)`. Preserve v24 behavior and prove original-value recursive scanning covers the raw-JSON recursive branch for this exact canonical dict. No fixed carry, regex truncation or policy narrowing. If exact equivalence cannot be demonstrated, stop P. Mapped pages remain in owned RSS.
3. On each chunk write, update size/hash; `flush`+`fsync`; close; require hash `A2_EXPECTED` and `len(expected)==224813`.
4. Publish with `os.link(partial, final, follow_symlinks=False)` (fails on existing final), then unlink the partial. No `store.write`/`private_file_excl` call is made for the payload; this is not a scan bypass.
5. Capture the published file with existing streaming `capture_file(..., private=True)` and write a tiny pin via the original store: exact stat/xattr/ancestor record, size/SHA/count, source/candidate/batch and writer version. No payload is retained. Do not bind spill as an `extra_input`; use §9 standalone supplemental audit and explicitly exclude it from original phase-seal coverage.
6. Guard the ENTIRE operation: reject an already-poisoned store; on EVERY `BaseException`, poison the store, preserve partial/final evidence, release no original roots, and preserve cancellation/resource/cleanup classification. Dedicated `b1_a2_expected_spill_*` errors cover new validation failures without secret text. This covers scan/encoding/write/fsync/close/link/unlink/pin publication.

The pre-scan is O(targets) and is not zero-cost; P budgets it and does not claim the writer bypasses the scanner. The pin contains exact size/SHA AND original capture stat/xattrs/ancestor metadata for within-batch continuity; restoration never extends identity across batches. The spill is batch-private and is never restored across batches. Do not call `builder.bind_input` on it or add it to the source manifest; record it only through its pin.

### 3.3 Restore, alias and peak rules

- Every restore uses existing `validate_file` immediately BEFORE and AFTER, a no-follow regular-file open with correct owner/mode, and fd `fstat` matching the captured identity before and after. Hash/size the EXACT bytes parsed. `_restore_expected` checks exact recursive JSON types/string keys, 224813, target key set and `A2_EXPECTED`; the original before-release type audit rejects tuple/custom/non-string-key conversions. Delete raw bytes before compare; no full re-canonicalization.
- `_restore_jsonl(captured_record, count)`: binary canonical-row loop with actual-byte SHA/size and before/after capture/fd validation. A2 preserves bound request2 bytes/ID sequence/count/uniqueness, not just an ID set. A3 preserves bound request3 bytes and exact required_ids sequence; derive every journal path by the original index/new_parent rule. Canonicalize only one row at a time.
- `_restore_a3_document(pin)`: actual-file identity and parsed-byte verification as above; exact fresh artifact bytes, 762 cases, `required_ids == [case['id'] for case in cases]`, uniqueness and exact lock_cases. **Never** substitute the frozen fixture.
- Alias rule: A2 expected/requests are independent restored objects; `compare_a2` only uses dict/set lookups. A3 `compare` zips document cases with requests by order; controls index by id; `host_required_mutation` selects one spec by id; `check`’s `fault_spec is` relation remains inside the same parsed spec. No cross-root identity is required. Control C14 proves this.
- Peak rule: expected and A3 document are never live together. Each restore transiently holds the raw artifact plus the restored object; the raw is deleted immediately after parsing. A3 `compare` still builds `response.read_bytes().splitlines()` and full rows (original comparator); this is one unranked residual window, not a demonstrated worst window. If it alone exceeds owned 2 GiB, P fails and only Q (baseline removal) or a stop is allowed.
- Unchanged individual peaks: original `verify_a2_inputs` still builds the full canonical expected bytes, original A3 `prepare` still builds the canonical `journal-case-set.json` write copy, and the restored document still lives during the W-g cargo/host-mutant control. P does not reduce those windows; they remain measured residual risks.
- No GC, allocator purge or new process is added. No claim is made that RSS returns to the OS.

## 4. Conditional candidate Q — four formal roots only after a clean P resource failure

Q keeps P unchanged. Trigger ONLY: P’s fresh 278 prefix, before A4/PG/formal evidence, fails solely on a resource limit with source, monitoring, evidence and native cleanup clean. ANY P FULL1/FULL2 failure stops B1 and NEVER triggers Q. P qualification is not transferred.

In `v25/harness/m1_b1_suite.py`, after `_run_case_phase` returns and before `run_prior_sealed`:

1. Audit the exact graph types of `(matrix, case_proofs, native_proofs, receipts)` recursively. Allow only exact built-in containers/scalars selected by the audit; reject custom objects, callbacks, frames, exceptions, handles, persistent IDs or unknown types. If the audit fails, Q is blocked; no arbitrary unpickling.
2. Pickle the **one tuple** with protocol 5 into a private, versioned, batch-bound file through `gzip.GzipFile(..., compresslevel=1)`; stream to a private partial, hash+fsync, exclusive publish, pin size/SHA/version. One graph preserves shared references; do not JSON-encode four roots separately.
3. EXPLICITLY clear all FOUR caller-owned locals in `run_formal_candidate`, plus all temporary references, leaving only the small pin. Helper-local tuple deletion alone is insufficient. No GC or external process. Apply corrected scan/poison/capture contracts; exact native-type/alias/depth/cycle audit gates Q.
4. Restore only after A4, integer environments and input checks, immediately before the original late `load_catalog()`/`typed_equal(matrix, reloaded_matrix)`. Use a restricted `Unpickler` (`find_class` and `persistent_load` raise), verify the pin/version first, and restore the original four roots. `matrix` still participates in the original `typed_equal`; `receipts` still receives resolution proofs; `case_proofs`/`native_proofs` still feed `build_resolutions`.
5. Q is a new candidate: new source aggregate, controls, R4 receipt, fresh 278 prefix, audit, FULL1, audit, fresh FULL2. Q’s benefit is unproven; it is not a promise that late restore is cheaper than the baseline it removes.

## 5. Bounded validation and qualification

### 5.1 Static/control gates before any runtime

- `_canonical_chunks` byte equality against `canonical()` for representative expected targets: bool, hex, reason, `python_failure`, span, numbers, Unicode, nested lists, large integers; then verify the full spill hash is exactly `A2_EXPECTED`.
- Writer negatives: injected secret, scan failure, short write, existing final, symlink, wrong hash/size, partial left; store is poisoned and no release occurs.
- Restore negatives: one-byte tamper, truncation, extra byte, wrong count (224812/224814), duplicate/missing id, non-canonical line, A3 wrong SHA, wrong id order/path; all fail with the dedicated `b1_*` reason.
- Lifecycle/AST: each original producer/comparator/control appears once, directly, in original order; expected is gone before A3 `prepare`; document/requests are gone before commands; restores occur only before their consumers; `run_prior` and `run_a4` bytes are unchanged; second independent prepare and `_request_bytes_equal` remain.
- A3 artifact control: restored document equals the fresh producer artifact, not the frozen fixture; 762 IDs/locks; evaluator still reads `journal-case-set.json`/`journal-requests.jsonl`.
- Alias control: A2/A3 compare results, all original controls and the host-mutant detection are identical on restored values; no cross-root identity assertion is introduced.
- Re-run applicable W1 689/A4 and W2 controls; new source aggregate; re-run the exact R4 predicate and issue a new receipt only if it is candidate-bound. No baseline/allowlist/normalizer change.

### 5.2 Qualification chain (no synthetic 30 s A/B)

1. **Fresh P prefix:** original production path, 278 commands (23 compile included), stop at `_diagnostic_stop_after_prior`, explicit AFTER, exit 2; A2/A3 seals 278; no A4/PG, no formal evidence, no PASS. Any prior-window resource failure is sealed.
2. **Independent prefix audit:** exact 278 digests, 23 labels, A2/A3 evaluator/captures/readsets, two seals, AFTER and all terminals; no A4/PG/consume claims.
3. **FULL1:** 284 commands; 6634 requests, 607 obligations, 6679 assertions, 30 golden, 3 mutants, 6 overlays; A2 224813; A3 762+3 locks; H42 42+4 integer env; A4 PGNUM 24672/27 detectors/229 responsibilities; sole PG owner; all original guards/cleanup; no provider.
4. **Independent FULL1 audit**, then **fresh FULL2** on the same candidate. FULL1’s success is not transferred; no cross-batch or cross-candidate stitching.
5. **Q path only:** after a clean P resource failure, build Q, re-run controls/R4, then the same fresh 278 → audit → FULL1 → audit → FULL2 chain. P’s prefix/audit is not Q’s.

Preserved guards: frozen 689 exact; owned/inner 2 GiB each (owned includes the live parent); command 240 s; output 32 MiB; start 13 GiB; run free 8 GiB; scratch 6 GiB with 5.5 GiB abort; production Guardian 14400 s / owner 14430 s; offline 125 packages / 7997 files / jobs 1; sole PG owner; no provider sockets; original native EPERM/UNKNOWN/GONE and cleanup-failure semantics.

### 5.3 Stop rules

- Any infrastructure, source, monitoring, evidence, cleanup or actual EPERM failure: stop the whole chain; never start Q or a FULL.
- P resource failure with clean cleanup: seal P; Q may be formed once as a new candidate. P resource failure with dirty cleanup/source drift/monitor loss: stop B1.
- Q resource failure, Q/FULL late failure, or any FULL1 failure: stop; no unchanged retry, no third candidate, no budget/guard relaxation, no cross-batch PASS.
- A FULL2 is conditional on FULL1’s independent acceptance; a PASS is only the same candidate’s own complete evidence set.
- B1 success does not complete M1; B2→B3→C1→C2→C3→C4→C5→G remain.

## 6. File impact

| File | Change |
|---|---|
| `v25/harness/m1_b1_regression.py` | P: private canonical stream/writer/restore/window helpers; `_b1_prior_glue` sequence above; no change to `run_prior`/`run_a4` bodies |
| `v25/tests/test_b1_prior_lifetime_controls.py` (new) | writer/scan/pin, restore negatives, lifecycle/AST, alias and second-prepare controls |
| `v25/harness/m1_b1_suite.py` | **Q only:** four-root checkpoint, release, restricted late restore around the existing late catalog step |
| `v25/tests/test_b1_prior_root_checkpoint_controls.py` (new, Q only) | type audit, restricted unpickler, alias/shared-reference roundtrip, corruption and restore-position controls |

Unchanged: `common.py`, `m1_a2_contracts.py`, `m1_a2_helper.py`, `m1_a3_contracts.py`, `m1_a3_review_controls.py`, `test_m1_a3_journal.py`, evaluator/phase-facts, A4/frozen 689, original producers/comparators, second independent prepare, budgets and terminal/ledger schemas.

## 7. Implementation order and root checklist

1. Root accepts r3 and confirms the 13 GiB preflight with mandatory inputs plus the spill reserve; if not, stop runtime work without deleting protected evidence.
2. Implement P atomically (writer + release points + restores + controls), run §5.1, freeze the new aggregate and R4 receipt.
3. Run fresh 278 prefix → independent audit → FULL1 → independent audit → fresh FULL2. No cold A/B and no extra Oracle.
4. Only after a clean P resource failure, implement Q as a distinct candidate and repeat step 3. Record every actual exit/terminal; never fill missing evidence with historical results.

Root checklist: [x] r3 design reviewed and revised / [x] r3 accepted for implementation / [ ] preflight+inputs+spill reserve / [ ] P controls+new aggregate+R4 / [ ] 278 prefix audit / [ ] FULL1 / [ ] FULL1 audit / [ ] FULL2 / [ ] Q only if triggered / [ ] B1 status updated only from same-candidate evidence.

## 8. Unresolved gaps (explicit, not hidden)

1. Exact canonical expected size, spill write/restore peak, and whether 13 GiB + mandatory inputs + spill reserve remains above the gate are unmeasured. Runtime preflight decides; no arithmetic from prefix samples.
2. `JSONEncoder.iterencode` byte equality must be proven for every actual expected target shape. If any shape differs, P stops; no `repr`, normalizer or approximate encoding.
3. A3 `compare`’s original `read_bytes().splitlines()` + full rows may still exceed 2 GiB even with both generations separated. P cannot change the comparator; Q may remove the 611 MB baseline, otherwise stop.
4. Q’s four-root type audit is not done. If any root contains non-builtin/global/alias-sensitive objects, Q is blocked; no arbitrary pickle.
5. `scan_secrets(expected)` may reject or be slow on real expected data. Rejection stops P; no silent or partial scan.
6. The spill/pin/markers are not covered by original phase seals. `_FIXED`/`_TREES` are required captures rather than a closed root whitelist; no evaluator change is needed. Their complete identity and lifecycle require the separate supplemental audit in §9.
7. R4 may bind candidate/source in addition to function bytes; re-run and issue a new receipt if required. Never normalize or delete the predicate.
8. No allocator/cycle attribution is established. P’s success would be empirical lifetime reduction, not proof that arenas returned memory; Q’s benefit is likewise unproven.

SQL_LOAD_ORDER = N/A (no SQL change). B1 remains **UNVERIFIED**; M1 remains **INCOMPLETE**.

## 9. Root design reconciliation and mandatory implementation contract

Root read the full 80-line `docs/reviews/v25-m1-b1-joint-repair-r3-design-critique-2026-11-13.md`. The following dispositions close design issues at the specification level; passing implementation controls and production runs remain required. This section governs any older shorthand in tables or unresolved-risk descriptions above.

| Finding | Disposition | Required correction and evidence |
|---|---|---|
| B1 complete secret scan + poison | accepted | §3.2 uses original recursive value scan plus complete mmap raw-regex scan, exact policy/v24 equivalence, and every-BaseException poisoning. No fixed carry or mapped-buffer type loophole. Implementation documents the proof and tests long cross-window raw tokens, nested JSON/string encodings, secret keys, all original patterns and v24 sentinels; failures release nothing. |
| B2 actual identity and shape | accepted | §3.3 requires `capture_file(private=True)`, before/after `validate_file`, fd/path/stat/xattr/ancestor continuity, exact parsed-byte identity, native JSON type audit, exact A2 request sequence and A3 case/request order/lock/path rules. Negative controls include same-byte replacement, symlink and metadata change, not only tampering. |
| M1 encoder and failure boundary | accepted | Full actual expected hash is authoritative; finite controls cover original actual shapes, large scalars/integers/Unicode, depth/cycles/nonfinite/unsupported values. No fixed encoder-memory claim; all partial encode failures poison without releasing roots. |
| M2 unranked residual copies | accepted | Table `none` means no retained A2/A3 graph, NOT zero parent RSS. Retain unranked costs: bind_input/assert_stable whole-file rereads; file_identity(response2); A3 splitlines/control rows; second canonical write; A2/A3 evaluator and journal-path parses/canonicalization. Do not modify original builder/evaluator. Existing sampled guards decide actual success. |
| M3 supplemental audit | accepted | New B1-private audit records exact spill/pin/marker captures, full bytes, scan/poison facts, source/candidate/batch and lifecycle event evidence; independently validate after run. These are separate from original 278 seals/readsets and terminal schema. No evaluator or `_FIXED`/`_TREES` changes; do not bind spill as extra_input. |
| M4 Q trigger and caller roots | accepted | ONLY a clean resource failure of P fresh278 prefix triggers one Q. No FULL failure triggers Q. Release all four caller locals, not helper aliases. Before Q: exact type/key/depth/cycle/alias audit and restricted restore. Register pickler/unpickler memo + original/restored-root/late catalog peaks. Q never inherits P runtime qualification. |
| M5 disk reserve | accepted | Full-spill control measures exact deterministic bytes and records partial/pin/markers plus other required fresh-workspace reserve. Materialize mandatory inputs BEFORE freeze. Recheck immediate launch free space with that explicit reserve while retaining original13GiB start,8GiB runtime,6GiB scratch/5.5GiB abort. This is planning accounting, not a replacement resource gate. Unknown/insufficient reserve stops runtime; no on-run restore. |
| C12 provenance | accepted | Corrected to L1 frozen-fixture suggestion; L2 fresh-artifact recommendation preserved. |
| expected key order | rejected as a defect | Original compare_a2 iterates response rows and uses ID lookups; canonical order does not change mismatch order. Original consumers and mismatch-write/require sequence remain. |

Implementation may now proceed with P only. Q implementation is conditional on its actual trigger; no new generic review/Oracle/approval round is introduced. Ordinary scoped implementation corrections are authorized. Report source, controls and supplemental audit deliverables before root dispatches production qualification. No staging/commit/push until full milestone gates apply.

