# v25 M1 B1 joint repair r3 — bounded design critique

2026-11-13. Design review only; **B1 UNVERIFIED / M1 INCOMPLETE**.

## Scope and verdict

- Reviewed `docs/plans/v25-m1-b1-joint-repair-r3-2026-11-13.md`, 184 lines, SHA256 `975dfb0129a8375b2ebb928d1e2a3fedd73a298dbe28cd4ebc1f3bf742c301e5`, in bound worktree `v25/m0-baseline`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`.
- Read the complete two-lane export through its end marker: `prompt-exports/oracle-plan-2026-11-13-150357-new-chat-83319f-3014.md`, SHA256 `cf3e8cc3489d60587e59dc2ed41da0381295bebb8882b71c3c92be4679958c02` (815 logical lines; `wc -l` is 814 because the final line has no newline). L2's interrupted fragment ends at line 510; its complete restart is lines 512–813.
- Also checked r2 SHA `f4be49761b67ac923e0bdf5a53fe7c8b517c94e8bcb76b90bf33a7dd1d886ad9`, prefix-03 follow-up SHA `34c153b9f72cc72b3432bbd2d9dcc9f9e5cb826891dc471a68c6922d397aeff4`, and targeted current source.
- No implementation, tests, PG/provider/Oracle/archive/Git/source/shared-plan writes were performed. Archive receipt/index did not need reopening; no restore was performed.
- **Verdict: not implementable verbatim, but implementable after the mandatory corrections below.** Root can fold them into r3 and delegate directly; no new Oracle, planning round, source-scope expansion, budget, or acceptance count is needed. P may proceed after B1–B2 and the P-relevant majors are corrected; Q remains conditional.

## Blockers — mandatory correctness fixes

### B1. The 64 KiB carry is not the existing raw secret scan

Evidence: `EvidenceStore.write` scans the value and then `private_file_excl` scans the complete encoded bytes (`v25/harness/common.py:186-195,204-226`). The raw patterns include unbounded `\S+` and `.*` (`common.py:96-110`), and the value scan also invokes the v24 scanner (`common.py:141-153`). A bounded carry cannot prove equivalence for overlong tokens or whole-buffer context; repeated chunk calls also do not reproduce the raw-JSON recursive branch.

**Correction:** keep one `scan_secrets(expected)` on the original value, but replace carry scanning with a complete raw scan of the finished partial before publication. A bounded implementation may apply the existing `_SECRET_PATTERNS` and `_RAW_SECRET_KEY`, with identical flags/sentinels, to one read-only `mmap` of the regular file; do not call `scan_secrets(mmap)` (its bytes branch does not accept mmap), do not chunk the regex input, and do not materialize `bytes(mmap)`. Preserve the v24 behavior and document why the original-value recursive scan covers the raw-JSON recursive branch for this exact canonical dict; if full equivalence to the existing raw scan cannot be demonstrated, stop P rather than narrow policy. Include mapped-page RSS in the residual-memory register.

Mirror `EvidenceStore.write` poison semantics with one guarded operation: reject an already-poisoned store; on every `BaseException`, poison it, retain partial/final evidence, release nothing, and preserve cancellation/resource/cleanup classification. Use dedicated `b1_a2_expected_spill_*` reasons for new validation failures without exposing matched content. Cover pre-scan, encoding, write/fsync/close, scan, hash/count/type checks, link/unlink, and pin publication.

### B2. Restore pins do not yet prove the actual file or restored shape

The proposed pre-`stat` plus size/SHA and count checks (`r3 §3.3`) do not establish path/fd identity continuity, and `_restore_jsonl(path,count)` does not require the bound request byte identity. A3 also needs exact case/request order and path binding, not only unique IDs.

**Correction:** use the existing streaming `capture_file(..., private=True)` at publication and `validate_file` immediately before and after each restore (`v25/harness/m1_b1_phase_facts.py:83-119,155-170`). Preserve their stat/xattr/ancestor metadata in the B1-private pin. For the actual restore open, reject symlink/non-regular/wrong owner-mode, compare `fstat` with the pinned identity before parse and again after reading, and verify exact size and SHA of the bytes actually parsed. A validation failure is fail-closed; never substitute another artifact.

Require all of the following before invoking an original consumer:

- expected: exact top-level/target recursive types, 224813 entries and target key set, plus `A2_EXPECTED`; reject tuple/custom/non-string-key conversions rather than relying on JSON's canonicalization to hide them.
- A2 requests: the actual bound `request2` size/SHA and capture identity, canonical rows, count and unique IDs; compare the ID sequence with the original request-artifact sequence, not merely a set.
- A3 document: exact fresh `journal-case-set.json` identity, 762 cases, `required_ids == [case['id'] ...]`, uniqueness and exact `lock_cases`.
- A3 requests: exact fresh `journal-requests.jsonl` identity, canonical rows and `id` sequence equal to `required_ids`; derive each path exactly as the producer does: `store/journals/<index>[/new]/journal.jsonl` according to `new_parent` (`m1_a3_contracts.py:274-287`; independently rechecked at `m1_b1_phase_facts.py:567-580`).

Retain the disclosed raw-bytes-plus-object parse peak; exact hashing does not remove it.

## Major — bounded corrections and checks

### M1. Streaming canonical equality needs failure and type boundaries, not assumptions

`canonical()` is one-shot `json.dumps` (`common.py:86-89`); `JSONEncoder.iterencode` may take a different encoder path. The full spill SHA before release is therefore the authoritative byte check, not representative samples alone. Add the actual full expected SHA check plus an exact-type audit before releasing the original. Bounded controls must cover large scalar strings/ints, non-ASCII text, nested values, deep recursion, circular input, and non-finite/unsupported values. A large scalar can still be yielded as one large chunk; circular/depth errors can occur after a partial exists. Such failures must follow B1's poison/no-release path. Do not add a normalizer or claim fixed-size encoder memory.

### M2. “None (parent)” and “worst residual window” omit mandatory raw-read peaks

Keep the large-object lifetime table, but rename those cells to mean no retained A2/A3 graph and add an unranked transient/residual register. Current code repeatedly materializes bytes:

- `bind_input` uses `path.read_bytes()` (`m1_a3_build.py:65-67`); every command's before/after `assert_stable` rereads every `extra_input` (`m1_a3_build.py:49-61`; `m1_b1_build.py:101-128`). This includes both requests and both responses after binding.
- `file_identity(response2)` reads 159603235 bytes at once (`test_m1_a3_journal.py:27-34`); original A3 compare/controls also read and split the full response.
- The unchanged second prepare writes full canonical expected (`m1_b1_regression.py:89-97`).
- A2 evaluation holds restored expected/requests while rereading two complete request files and canonicalizing expected (`m1_b1_resolutions.py:86-100`). A3 evaluation and `_journal_paths` fully read case-set, requests and fixture (`m1_b1_resolutions.py:101-123`; `m1_b1_phase_facts.py:567-580`).

Do not modify builder/evaluator to fix these in P. Measure them through the existing markers/samples and original 2 GiB guards; remove the claim that A3 compare is necessarily the worst window. Q removes only the four formal roots, not these copies.

### M3. New artifacts need a standalone supplemental audit, not evaluator changes

`_FIXED`/`_TREES` enumerate required captures; they are not a closed root-member rejection (`m1_b1_phase_facts.py:31-59,656-719`). Thus the spill, pin and window files need not be added to the evaluator, and leaving the spill unbound avoids further `extra_inputs` rereads. However, they are also **not covered by the original A2/A3 phase seals**.

Specify a separate supplemental audit artifact that checks their capture records, exact bytes, scan/poison outcome, lifecycle markers, batch/source/candidate binding and no cross-batch reuse. Keep this audit distinct from the original 278 seals/readsets and terminal schemas; never describe the original seals as covering these additions. No `_FIXED`/`_TREES` edit is required by the inspected source.

### M4. Q must be prefix-triggered, actually release caller roots, and disclose pickle costs

Resolve §4 versus §5.3 as follows: **Q is allowed only after P's fresh 278 prefix fails solely on a resource limit with clean source, monitoring, evidence and native cleanup, before A4/PG and formal evidence.** Any P FULL1/FULL2 failure stops B1; it never triggers Q. Seal the failed P prefix; form Q once with P plus the checkpoint change, a new aggregate, controls and R4, then run Q's own fresh 278 → audit → FULL1 → audit → FULL2. Transfer no P runtime evidence or qualification.

At the checkpoint site in `run_formal_candidate`, explicitly replace all four caller-owned roots with the small pin (`m1_b1_suite.py:424-426`); deleting a helper-local tuple alone cannot release them. Audit exact scalar/container types, non-string keys, depth/cycles and aliases before writing; reject unsupported/cyclic graphs rather than recurse forever in the scanner. One pickle graph is required to preserve cross-root aliases, and restricted restore must continue rejecting globals/classes and persistent IDs.

Apply the corrected private scan/poison/capture contract to Q too. Disclose both peaks: pickler memo plus the original graph during checkpoint, and unpickler memo plus all four restored roots immediately before `load_catalog`, followed by `reloaded_matrix/cases` and late resolutions (`m1_b1_suite.py:434-448`). Gzip streaming bounds neither memo nor restored graphs. Any Q or later FULL failure stops; no third candidate.

### M5. Convert the 13 GiB statement into a concrete prelaunch check

The recorded 280039424-byte margin is not a spill reserve. Before the fresh freeze/launch, materialize every mandatory input and obtain the exact deterministic spill size from the full-spill control; include partial/pin/marker and, only for Q, checkpoint space in the stated reserve. Recheck actual free space immediately before launch with that reserve so the original 13 GiB start requirement remains satisfied. If the exact reserve is unavailable or insufficient, stop runtime work; do not estimate from prefix RSS, restore archives during P, or change the 13/8 GiB and scratch guards.

## Minor corrections and confirmed invariants

- **C12 attribution is wrong:** frozen-fixture restoration is L1's proposal (export lines 51, 94, 134–137, 174), not L2's. Complete L2 uses the fresh producer case-set (lines 353–354, 635–642). Set C12 to L1; retain C13 as L2. Keeping the fresh artifact is the correct P choice. The evaluator's `typed_equal(document,pinned_fixture)` (`m1_b1_phase_facts.py:569-572`) is an additional check, not permission to substitute the fixture for producer provenance.
- A2's canonical key sorting does not reorder mismatch output: `compare_a2` iterates response rows and uses expected/requests by ID (`m1_a2_contracts.py:570-588`). No correction is needed there.
- Preserve the r3 direct original comparator/control sequence, original mismatch writes/single require, two independent A2 prepares, `_request_bytes_equal`, unchanged `run_prior`/`run_a4`, no new command, and fresh A3 artifact restore. These are compatible with the inspected source.
- Keep frozen 689, 278 prior/284 late with 23 compile included, all frozen counts, owned/inner 2 GiB, original cleanup/EPERM rules, sole PG owner and no-provider constraints exactly as r3 states.

**Implementation disposition:** after the above edits, the design is bounded and delegable. Remaining unknowns are runtime/resource results and explicitly gated type/encoding checks, not reasons for another design or Oracle round.
