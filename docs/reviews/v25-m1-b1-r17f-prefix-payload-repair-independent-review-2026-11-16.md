# Independent review — r17f prefix payload-pin repair

Date: 2026-11-16

Package: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17f-prefix-payload-repair-01/`

## Verdict

**ACCEPTED**

`blocking: []`

I independently accept the reviewed seven-file candidate for the next gated step: `SIGN-R17F.py`, followed only by separate apply authorization. This is not production authorization, PREPARE execution, runtime launch, B1 acceptance, or M1 completion.

All load-bearing conclusions below were recomputed from current bytes and filesystem metadata. I used independent read-only Python 3 invocations with `-B` for hashing, `lstat`/mode checks, JSON comparisons, AST/literal parsing, and static replay. I did not execute any package build, verification, signing, apply, finalization, preparation, validation, or launch script.

## 1. Evidence index and package identity

`EVIDENCE-INDEX.json` declares 32 entries. I recomputed every referenced absolute path, regular-file type, byte size, SHA-256, and permission mode: **32/32 match**, with 32 unique labels and 32 unique paths. This includes the live outer file and the 12,649,924-byte sealed index, not merely the seven candidate files.

Recomputed package-level identities:

- `EVIDENCE-INDEX.json`: 11,882 bytes, mode 0600, SHA-256 `fdb0d382bdde4cc02bc1e74dc9f9f73b52a0f4a8eb687f825948568628364a56`.
- `R17F-CANDIDATE-RECEIPT.json`: 10,378 bytes, mode 0600, SHA-256 `29721b9d333945515046ed42469db7961c68b0ca2967aa23d6730b0c18e46bde`.
- `R17F-VERIFY-RECEIPT.json`: 10,468 bytes, mode 0600, SHA-256 `9e5bc46c98a0fe3679dc14498078f6815567dbc42171a35bc7ef7f746d058a61`.
- `R17F-PREFIX-DELTA.json`: 16,209 bytes, mode 0600, SHA-256 `b5444386b81802d9a8e52d2a0303f906629a7950a2a53a7d04b0f1d3c50ce67c`.
- `R17F-FIELD-DIFF.json`: 8,101 bytes, mode 0600, SHA-256 `2a58c495b282f2b5f81e31ca08d42fd0f638830c4ef18d8386ec8166584de54a`.

These match the handoff pins where applicable. Every candidate, delta, expected-live-after, derivation, evidence-index, verify-receipt, and field-diff pin embedded in the candidate receipt also resolves to the corresponding current bytes.

## 2. Candidate closure and seven-file pins

`candidate/prefix/` contains exactly seven immediate regular files and no other object: no extra directory, symlink, `*.pyc`, or `__pycache__`. All seven files are mode 0600. The preserved `superseded/prefix/` and predecessor r17e candidate have the same seven-file closure.

The independently recomputed before/after identities are:

| File | Size before/after | Before SHA-256 | After SHA-256 |
|---|---:|---|---|
| `RESERVE-ADMISSION.json` | 2,054 / 2,054 | `8b6fd88518fce8d34e510f242760b75f08a560cb2147f1a1c2de889b93fbbbd9` | same |
| `ROOT-CANDIDATE-RELEASE.json` | 1,969 / 1,969 | `fd984f34e1997fbd0d48a2739ee6bdcf4baae9ae4ac858068e8e154d7dfd599b` | same |
| `LITERAL-SPEC.json` | 108,503 / 108,503 | `08ee35a405c243670d894bacfe5619ea3b0663c5246c2d3c1ef61d5a42260e64` | `a908e2ecef912308bf71e26c872771616179dfd051a0ae773368ad4c99896c19` |
| `ROOT-OWNED-VALIDATION.py` | 15,837 / 15,837 | `156d273124724c1ef8c56f300bf4493a616c4cbc1b1cd652563a4ae8bde5bdf5` | `80701f080fe9cd1681772b945ab9334fe9ffa8a8e5814ddb976710f468982844` |
| `ROOT-OWNER-LAUNCH.json` | 1,198 / 1,198 | `4a942427e3254a2e5a4838dd347f3e4f816cb6b8819ae9606714c65b5603c6fb` | `5f717af61a27f3f07c83cd7668a77a00b3cef7469ba5a3bb566ef2ee7a2f5333` |
| `LANE-RELEASE-FIELD-CONTRACT.json` | 2,034 / 2,034 | `9ef0b58627086bfc21baa1c9cf9a9f9c40ecac23cb7cbdb803a736fa0e8b31cf` | same |
| `UPSTREAM-INPUTS.json` | 3,553 / 3,553 | `aa6ce44097f6351d1cbf77e27604e4ed07e205baf6fcf402a6703fcb6d862104` | same |

For every file, current live bytes == preserved before-bytes == r17e candidate bytes. Thus the four files outside the repair are byte-identical to the r17e candidate, and there is no live drift at review time.

## 3. Exact change set and replay

My own recursive, type-sensitive JSON diff and line-by-line text diff found exactly **three changed files and four changed scalars**, with no additions or removals:

1. `LITERAL-SPEC.json`
   - `/payload/sha256`: `d714d66db96b71f9a7a9d11cec744a3fa08770071c4e66b99e436fabc4dc9af1` → `743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94`.
   - `/payload/size`: `59376` → `59615`.
2. `ROOT-OWNED-VALIDATION.py`, only line 52
   - inline spec SHA: `08ee35a405c243670d894bacfe5619ea3b0663c5246c2d3c1ef61d5a42260e64` → `a908e2ecef912308bf71e26c872771616179dfd051a0ae773368ad4c99896c19`.
3. `ROOT-OWNER-LAUNCH.json`
   - `/root_owned_validation/sha256`: `156d273124724c1ef8c56f300bf4493a616c4cbc1b1cd652563a4ae8bde5bdf5` → `80701f080fe9cd1681772b945ab9334fe9ffa8a8e5814ddb976710f468982844`.

Each changed file has size delta zero; total size delta is zero. `R17F-FIELD-DIFF.json` agrees with this direct diff and has `outside_whitelist: []`.

I independently applied the four scalar edits to the preserved before-objects and canonicalized them: the result is byte-exact candidate data. Reversing the edits on candidate data reproduces the before-bytes exactly. All 14 delta before/after pins resolve to their named `superseded/` or `candidate/` object with matching path, size, hash, and mode.

`apply_write_set` is exactly these three live paths and no others:

- `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/prefix/LITERAL-SPEC.json`
- `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/prefix/ROOT-OWNED-VALIDATION.py`
- `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/prefix/ROOT-OWNER-LAUNCH.json`

## 4. Defect repair and pin chain

The live `v25/harness/m1_b1_outer.py` is 59,615 bytes, mode 0644, SHA-256:

`743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94`

The candidate spec payload pin has exactly that absolute live path, mode, size, and hash. The old spec retains the defective 59,376 / `d714d66d…dc9af1` pair, proving the before-state. Candidate `argv` contains one `--size` and one `--sha256`; their values are respectively `59615` and the live outer SHA-256 above.

Without importing any project module, I statically reconstructed the full-entry bootstrap and argv rules from the pinned outer source:

- all 44 outer argv elements match exactly, including its 73,214-byte embedded source (SHA-256 `d78f3fad1492e49a058201373d82eeba480d4e211ba4b4442799bd90654b69d0`);
- all 46 expected worker argv elements match exactly, including its 19,602-byte embedded source (SHA-256 `bf7cb65e55e2ab27e66b9b7b39245f7b9b38aec01a9df108822e8c52fcbab870`).

The downstream chain also resolves:

- Candidate validator line 52 pins the live spec path with size 108,503, mode 0600, and candidate spec SHA-256 `a908e2ecef912308bf71e26c872771616179dfd051a0ae773368ad4c99896c19`.
- Candidate launch JSON pins the live validator path with size 15,837, mode 0600, and candidate validator SHA-256 `80701f080fe9cd1681772b945ab9334fe9ffa8a8e5814ddb976710f468982844`.
- `superseded/MANIFEST.json` has seven `preserved` pins and seven `live_before` pins; **14/14** resolve to the correct current preserved/live bytes.

Candidate `UPSTREAM-INPUTS.json` is unchanged from r17e and from the preserved/live before-state. It is 3,553 bytes with SHA-256 `aa6ce44097f6351d1cbf77e27604e4ed07e205baf6fcf402a6703fcb6d862104`, exactly matching the delta and the required future `--root-inputs-sha256` value.

## 5. SIGN/APPLY static audit and current admission preconditions

I read `BUILD-R17F.py`, `VERIFY-R17F.py`, `SIGN-R17F.py`, `APPLY-R17F.py`, and `FINALIZE-R17F.py`; none was executed.

`SIGN-R17F.py`:

- refuses if the signed output already exists, the exact review is absent, or the review head before the supplemental heading lacks `**ACCEPTED**` and `` `blocking: []` `` (`SIGN-R17F.py:49-55`);
- requires a PASS verify receipt with no problems, checks candidate/delta joins and the repaired pin chain, then constructs an O_EXCL/mode-0600 admission (`SIGN-R17F.py:57-89`, `SIGN-R17F.py:152-156`);
- contains no subprocess, launch, PREPARE execution, or live-lane write operation.

Every literal signing precondition holds against current disk:

- upstream `root_final_candidate_release`, `root_run_release`, `current_controls_independently_accepted`, and `R4_named_function_rebind_independently_accepted` are all `true`;
- final `source_finalization_authorized` is `true`, and `control_delivery_sha256` is `73391da86a9a01048b608b1a9fb23f69fe49e212028c3302439e9e2862f04244`; the referenced control handoff itself is 7,181 bytes, mode 0600, with that recomputed hash;
- contract root release flags are both `true`, while `predecessor_independently_accepted` is `false`;
- reserve stage is `prelaunch`, `R_unmaterialized` is exactly 183,300,096, and 168,787,968 + 14,512,128 = 183,300,096;
- r17e admission has `prepare_executed: false` and `single_prepare_authorized: true`;
- live `preflight-02` is absent; `FROZEN.json`, `ROOT-RELEASE.json`, `run-01`, and `carrier-01` are also absent;
- all seven live files equal the r17e before-bytes, and the spec has the expected 14 environment keys;
- neither r17f `ROOT-PREFIX-PREPARE-ADMISSION.json` nor r17f `APPLY-RESULT.json` exists at review time.

`APPLY-R17F.py` requires the signed admission file, a clean PASS verify receipt, absent `preflight-02`, and exact live before-bytes for all seven files (`APPLY-R17F.py:39-59`). Its only live-lane replacements are the three named files, using same-directory O_EXCL temporary files, mode 0600, `fsync`, and `os.replace` (`APPLY-R17F.py:61-84`). It then requires all seven live files to equal the candidate and writes only its O_EXCL `APPLY-RESULT.json` evidence. It imports no subprocess module and contains no PREPARE execution, Git, PG, provider, carrier, or launch call.

The candidate receipt remains `status: CANDIDATE`; its acceptance/apply/launch/prepare/production/provider/PG/carrier/B1/M1 flags are false. All delta authority flags are false. The direct four-scalar diff contains no authority-field edit, so there is no hidden authority widening.

## 6. Independent reproduction of verification claims

The receipt itself has `status: PASS`, `problems: []`, and all six check groups PASS. I did not treat that as proof; the following are independent results.

- **Pin audit:** the documented audit convention enumerates 121 rows: upstream 6, spec 10, reserve 1, manifest 20, accept 35, static 49. Live has exactly one failing row, `spec/payload`, where both size and hash differ from live outer bytes. The seven-file overlay has **zero failures**. Overlay has 91 unique targets and 91 unique pin tuples.
- **Negative controls:** old payload produces exactly the `spec/payload` miss; the old inline validator pin lacks the candidate spec hash and retains the old one; the old launch validator pin has equal size but wrong SHA-256; replacing argv SHA with the old outer value creates exactly the expected full-argv mismatch at element 13.
- **Static PREPARE predicates:** all 11 snippets are present in live `PREPARE.py` and evaluate true from candidate/current inputs. The PENDING scan and complete R4 predicate also pass. No PREPARE code was run.
- **Replay:** before→after and after→before are byte-exact for every file, with zero total size delta.
- **Sealed index:** 33,592 rows and 33,592 unique paths. Exactly seven rows are excepted, and their set is exactly the seven live r17e paths. Of the remaining rows, **33,585/33,585** match current size and SHA-256; zero are missing and zero mismatch.
- **Source identity:** independent manifest expansion produced 750 files and aggregate `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`. The Rust workspace file set also matches the 29 manifest-pinned entries.
- **Opportunity state:** `preflight-01` is mode 0700 with ten regular files, all mode 0600. The production objects listed above remain absent. The candidate package still has no `*.pyc` or `__pycache__`.

# Supplemental Review

## Non-blocking receipt wording discrepancy

The receipt's `P1.reconciliation` prose says PREPARE makes 121 `verify()` calls and mentions only one duplicate. A direct static transcription of the actual call data flow gives **123 invocations**: `root_candidate_release`, `root_lane_release`, and `R4_rebind` are each verified a second time. The 121-row audit convention is obtained by removing those three repeated invocations from 123 and adding the one `reserve/static_recipe` pin, which PREPARE checks as an inline literal dictionary rather than through `verify()`.

This is a documentation inaccuracy, not a coverage or candidate defect. I separately audited the actual 123-invocation set: it also has exactly the one known live payload failure and zero overlay failures, and every actual verify pin is represented in the 121-row audit set. The static-recipe literal pin independently matches. The receipt's operative `pin_rows_total: 121`, failure counts, and PASS result are therefore correct; only its explanatory call-count prose should be corrected in a future documentation revision. No package bytes were changed for this note.

For clarity, the live 121-row convention has 92 unique pin tuples because the stale payload and current outer pins intentionally coexist on one target; the repaired overlay has the receipt's stated 91. This is expected and is not another discrepancy.

## Actions not performed and limits of acceptance

I did **not** execute `BUILD-R17F.py`, `VERIFY-R17F.py`, `SIGN-R17F.py`, `APPLY-R17F.py`, `FINALIZE-R17F.py`, `PREPARE.py`, or `ROOT-OWNED-VALIDATION.py`. I did not write the live lane, candidate, superseded files, delta, receipts, evidence index, or any other package file. I created no scratch files and left no `__pycache__`.

I performed no Git operation or mutation, no commit, no PG/database connection or transaction, no provider/network access, no carrier/launchd action, no runtime launch, and no capacity measurement. I did not perform post-apply verification or the single PREPARE; those remain future gates. Static AST parsing and compile-only syntax checks of reconstructed argv source did not execute that source or establish runtime acceptance.

Final disposition: **ACCEPTED**, with `blocking: []`.

Report: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-b1-r17f-prefix-payload-repair-independent-review-2026-11-16.md`
