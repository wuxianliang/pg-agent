# v25 M1 B1 I1 — three Major corrections receipt

2026-11-13. **Bounded corrections delivered; recommend unlocking I2 review/freeze/binding work. B1 UNVERIFIED / M1 INCOMPLETE.** This receipt does not grant production launch qualification. Coordinator-owned plan and original I1 receipt/delivery remain byte-identical. No further Oracle, prefix/FULL, build, PG/provider, Q, staging, Git object/ref write, commit or push was performed in this correction session.

**Oracle reconciliation:** one lane completed (`gpt-6.1-sol-xhigh`); `claude-opus-5-5` returned no response (`provider_error`). Export read through “End of Oracle group: 2 lanes above.” The failed lane supplies no findings or agreement. The completed lane's material claims are reconciled below.

| Claim, all from completed lane | Checked evidence | Disposition |
|---|---|---|
| T04 empty request pin permits unrelated KeyError | Original snapshot contains `{}`; corrected same-call baseline succeeds with a real request2 pin; 11 identity mutations produce specified ContractError reasons | accepted; corrected |
| fd ownership gaps in three P helpers and supplemental reads | Original open/hash/fdopen order; new immediate try/finally ownership; 9 helper and 8 reader fault controls | accepted; corrected |
| Increasing markers lack original execution bounds | Original reader only compares adjacent times; new original-phase/command/owner-terminal envelope and source/control binding; six boundary negatives; missing evidence CLI exit 2 | accepted; corrected |
| Recursive/v24 plus whole mmap scan follows contract | Scanner/chunks code unchanged; current T02 32 controls pass | accepted |
| Original direct calls, mismatch writes, finally, independent prepare are retained | Glue/run_prior bytes unchanged from pre-correction source; current exact inverse + 10 dynamic modes, 9 block controls, original 8 A2 controls pass | accepted |
| Three frozen functions unchanged | Current-source readiness exact DP0 bytes/SHA | accepted |
| Candidate freeze/R4/lane bindings/reserve are I2; production resource behavior unknown | No such run claimed; finite verification below | accepted as scope/limits |

## Exact edits and preservation

`ROOT=/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.
`BASE=$ROOT/prompt-exports/v25-m1-b1-i1-p-20261113-01`.
`C=$BASE/major-corrections-01` (fresh private directory, no historical attempt overwritten).

Exactly four existing files were edited:

| Path relative to ROOT | Bytes | SHA256 |
|---|---:|---|
| `v25/harness/m1_b1_regression.py` | 27337 | `af543bb6e399ffb4b76c021e15fcd594228e6f32006dc27e00e4a8e65d3596fe` |
| `v25/tests/test_b1_prior_lifetime_controls.py` | 33042 | `c292d553026dee94eeb218e0f2a3643e5e8da7674669fc18ada2fcf575d8e8ae` |
| `prompt-exports/v25-m1-b1-i1-p-20261113-01/supplemental-reader.py` | 21054 | `f9c2250364d079c7de5186a521b08b7c44178f73f1463f454a5cdb8b2fed4fa7` |
| `prompt-exports/v25-m1-b1-i1-p-20261113-01/supplemental-controls.py` | 10536 | `d2f7b68f47a748d55b4016c43563b7419dc8cef4a8ed295f8a0e5b450a1499c9` |

The old glue test was rerun, not edited. Private readiness.py was rerun, not edited. Before the first edit, exact original bytes of these files, glue/readiness scripts, old receipt/delivery and coordinator plan were saved under `C/before/`, indexed by `C/BEFORE.json`. Old attempts remain in place. Supplemental attempt-01's executed reader bytes are also retained as `C/supplemental-reader-at-attempt-01.py`; after adding source-manifest binding, these bytes were reconstructed by the exact inverse edit and verified against that attempt's recorded size/SHA. Supplemental attempt-02 uses the final reader SHA above. Final metadata check found the two private scripts at 0644; their modes were corrected to 0600 without changing bytes (`C/PRIVATE-MODE-CORRECTION.json`), followed by fresh supplemental attempt-03 and final verifier-02. Earlier captures/results remain historical, not rebound to the corrected metadata.

New authored files are this receipt, `C/run-control.py` (3233 B, `4c16f50234bdef92723a10b0012c8717337b47cf9c79889b57218b2f4c59bbd7`) and the preserved `C/verify-delivery.py` (5042 B, `de2e7965861277eeb2fb07dd79933a85973e06e0662084e538de0ea0e6bcd02b`) plus final `C/verify-delivery-02.py` (5076 B, `c2758bd8cd7df85971f05a92c34fae96b63ce05c7538df4ce6e63c04e6b23e7c`). All correction evidence, snapshots, scripts and this receipt have exact bytes/SHA in `C/CORRECTION-FILE-INDEX.json`; that index excludes itself to avoid self-reference.

## Corrections and finite controls

**Major 1:** every T04 mutation now starts with a successful `_b1_restore_a2` using valid expected/request2 artifacts and pins. Negatives catch ContractError only and check a closed reason set from the original identity validator (or the fd-end identity check for read replacement). All 11 platform modes were available, all positive baselines passed, all mutations rejected, and the store was poisoned. KeyError cannot satisfy these controls. No full-size or cross-uid mutation is claimed.

**Major 2:** immediately after obtaining each new fd, try/finally owns it across hash/set initialization and fdopen. On successful fdopen ownership transfers once to the stream; existing context cleanup handles body failures. The P store's original BaseException propagation/poison boundary is retained. Directed controls inject MemoryError at fdopen and post-open hash allocations, including the second hash in request2 pin/sequence initialization; assert the same exception object, exact `/dev/fd` count, EBADF on each opened fd, and (for P) poison plus subsequent write refusal. Nine P controls and eight supplemental-reader controls pass. Reader poison is N/A: it has no writable store. Existing writer fault controls also pass. The correction does not claim handling arbitrary simultaneous OS-close failure plus another exception.

**Major 3:** acceptance predicates are now explicit before any launch. Production timing input must supply original prior begin/end, the exact 13 replay/review/host command rows and command intents, matching owner intents/results, current source manifest, seven pinned source captures and the pinned successful glue source/order control. Captures are validated before parsing; source aggregate is recomputed from manifest rows, source-member size/SHA checked, and the glue control is bound to the executed source pins. Command rows join their original intents and complete owner-terminal fields. Owner prefix supplies the original monotonic start and argv digest; original elapsed_ns supplies the terminal endpoint. Source/candidate, paths, terminal status and command order are checked.

Observed-envelope predicates are:

- Every marker lies strictly inside original prior begin/end and markers strictly increase.
- 01/02 precede A2 replay start; A3 replay terminal precedes 03.
- 03/04/05 precede the first python-holder command; the last lock/tamper command terminal precedes 06.
- 06 precedes host-mutant build; host replay terminal precedes 07.

The exact-source transform/direct-call controls derive the intervening release/restore/comparator order, completion of controls after their last command, prior-record placement, and independent W8 reconstruction/write before original prior end. These are **source-order-derived boundaries**, not separately observed comparator clocks. Original `execute_prior` surrounds run_prior (including W8) and its original evaluation/sealing with prior begin/end. Prior/W8 contents/captures are independently checked by the reader. Original lane audit must still establish actual source/phase/seal/terminal provenance and all original resource/cleanup obligations; supplemental output alone never establishes production acceptance.

There is no demonstrated requirement for new comparator clocks, IPC, monitor or frozen producer/evaluator edits. The proof uses existing authoritative intervals plus exact source order. I2 must freeze these reader/predicate/source/control/manifest pins and bind actual original captures. Missing timing input yields `UNKNOWN_ORIGINAL_EXECUTION_TIMING`, `completed_supplemental_qualified=false`, CLI exit **2**; malformed/drifted inputs reject. No fallback to marker-only PASS exists.

Timing verification includes one positive and six negative **synthetic numeric predicate fixtures** (including increasing-but-outside and wrong replay/control/host boundaries); these are not observations of a run. An actual preserved historical A2 command/owner-intent/terminal triple exercises original schema and clock extraction, with three token/join/source negatives; it grants no current-source qualification. The current small_run has no production owner/phase evidence and correctly remains UNKNOWN. No current-production completed timing audit or full production-format audit path is claimed.

## Actual runs and association

`PY=/Users/wxl/Projects/pg-agent/.venv/bin/python`; cwd is ROOT. Each run uses the old receipt's exact E1 clean environment plus `GIT_OPTIONAL_LOCKS=0`; no PG* or provider key. Exact expanded argv/cwd/env, source pins, actual exits, stdout/stderr and durations are retained in `C/*-attempt-*.{launch,record}.json`. `CORRECTION-DELIVERY-02.json.records` repeats the exact argv arrays. The launch wrapper argv is `PY -I -B C/run-control.py <name> <attempt>`.

| Name/attempt | Actual child argv after `PY -I -B` | Exit | Wall s |
|---|---|---:|---:|
| lifetime/01 | `ROOT/v25/tests/test_b1_prior_lifetime_controls.py --a3-control-reference BASE/a3-control-input.json --a3-control-reference-sha256 92ce0021a9c35f98121b9f397ede94057745b146f06e755d3ac43e55f28f5171 --evidence-dir C/lifetime-evidence-01` | 0 | 1.097 |
| glue/01 | `ROOT/v25/tests/test_b1_prior_glue_controls.py --evidence-dir C/glue-evidence-01` | 0 | 1.532 |
| supplemental/01 | `BASE/supplemental-controls.py --evidence-dir C/supplemental-evidence-01` | 0 | 3.664 |
| supplemental/02 | `BASE/supplemental-controls.py --evidence-dir C/supplemental-evidence-02` | 0 | 3.640 |
| supplemental/03, final metadata | `BASE/supplemental-controls.py --evidence-dir C/supplemental-evidence-03` | 0 | 3.700 |
| readiness/01 | `BASE/readiness.py --evidence-dir C/readiness-evidence-01` | 0 | 1.210 |
| w1-copy/01 | `ROOT/v25/tests/test_b1_a4_copy_adapter.py --python PY --evidence-dir C/w1-copy-evidence-01` | 0 | 1.351 |
| w1-equivalence/01 | `ROOT/v25/tests/test_b1_a4_source_controls_equivalence.py --python PY --evidence-dir C/w1-equivalence-evidence-01` | 0 | 51.631 |

Both verifier invocations exited 0; final is `PY -I -B C/verify-delivery-02.py`. Its exact clean invocation is in delivery.verification_invocation. It also actually ran reader CLI on supplemental-03's positive recipe/delivery, with exact SHA flags, obtaining exit 2 and UNKNOWN; full argv/result is `C/READER-UNKNOWN-CLI-02.json` (3029 B, `4c89c1a708b4efa3900436e45ebfd78cfda4cbd8392a70f2a3ed27a1ef72e9ed`). This expected fail-closed result is distinct from the control runner's exit 0.

Current-source readiness: **750 files**, aggregate **`b8ecb28418e3fc19db4527e1a050c1c1eaf936c48d8b39bde119c1fe075a8295`**; frozen689 exact; canonical/lib insert-only 302/5 lines; 46-module import closure exit 0. Three functions remain exact DP0: run_prior 1550 B / `03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568`; run_a4 1569 B / `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2`; _request_bytes_equal 713 B / `564593d46c7434246a0273b6ee5f6fd4cb47ee17ed45535269450b541863929b`.

All correction launch records' repository source pins match the current source manifest. W1 equivalence observes the same aggregate (bounded source-control qualification; whole_live_equivalence=false). Final private reader/controls SHA are bound by supplemental-03 and final delivery; the private-only reader manifest-binding addition does not change the 750-file aggregate. No candidate freeze/R4 was executed.

## Applicability, Git clarification and limits

No 158 MB producer rerun was needed for this bounded correction. The original producer/verifier/scanner/chunks and business calls are unchanged. `C/SUCCESS-PATH-APPLICABILITY.json` records that the three edited helpers retain identical successful operation ASTs after removing only try/stream ownership scaffolding; new directed controls cover the changed exception paths. Current finite controls cover successful spill/restore plus corrected failures. The old actual count224813 / 158695957 B / `c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849` measurement remains historical, under old helper/wrapper pins. It is **not** represented as a full-spill run of the new module. No new full-sized resource/fault behavior is inferred. W2/W3 were not rerun: no changed cleanup, diagnostic, full-entry or transport source; their old finite results remain historical with old aggregate, not rebased current results.

The original I1 receipt's blanket wording must be read with its explicit exception: readiness03 invoked `git write-tree`, an object-writing-capable command, and returned the existing HEAD tree; no refs or staging changed. Readiness04 used read-only probes. This session used only read-only Git queries with optional locks disabled; HEAD `324ca7396b7f72ce5de8555766162bed618a630f`, branch `v25/m0-baseline`, empty staging and raw index SHA `46aee040565d0aa189cca2972efbc89934cfb46300f47f0d038353701c9c245d` remained unchanged from this session's BEFORE. No claim that historical readiness03 performed “no Git write” is made.

Recommend **I2 unlocked for its bounded freeze/recipe/binding work**: all three concrete Major corrections and affected finite checks are reviewable. No missing dedicated comparator clock blocks that work. Runtime remains unqualified until I2 and the original per-lane chain supply actual source/phase/command/terminal captures and acceptance. Missing/partial evidence remains UNKNOWN; interrupted-run/Q cleanliness, lane reserve/F_launch, production resource fit, actual 278/284 command acceptance, PG responsibility and complete B1/M1 acceptance remain unproved.

Final private delivery: `C/CORRECTION-DELIVERY-02.json`, 20924 B, SHA256 `2799bc6f36aad1cb33ab1dfe0124305cca24dd8e72f70397239a5c7c312b3491`. Earlier `C/CORRECTION-DELIVERY.json` is retained unchanged. Old `BASE/I1-DELIVERY.json` remains unchanged. Stop at this bounded correction delivery.
