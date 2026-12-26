# v25 M1 B1 r17h numeric-freeze reconciliation appendix — candidate root addendum (UNSIGNED)

**Status: `CANDIDATE` — unsigned, not a root act, not a B1 release.**

| Field | Value |
|---|---|
| `status` | `CANDIDATE` |
| `root_signed` | `false` |
| `root_allocated` | `false` |
| `b1_release` | `false` |
| `m1_complete` | `false` |
| `milestone_acceptance` | `false` |
| `event` | `C01-NUMERIC-R17H-FREEZE-01` |
| `executed_package` | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-01/` |
| `unexecuted_package` | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-02/` (`C01-NUMERIC-R17H-FREEZE-02`) |
| `prepared_under` | `C01-NUMERIC-R17H-FREEZE-01-RECONCILE-REVIEW` |
| `date` | 2026-11-17 |

## 1. Purpose, authority, and effect

This appendix is the reconciliation record requested under `C01-NUMERIC-R17H-FREEZE-01-RECONCILE-REVIEW`. It is drafted as a **candidate root addendum** to the executed numeric freeze. It has no effect as a root act until a separate, explicitly authorized root signature pins its bytes.

The freeze execution authorization recorded in `AUTHORIZATION.json` is exactly:

> `授权 C01-NUMERIC-R17H-FREEZE-01`

The drafting authorization is `C01-NUMERIC-R17H-FREEZE-01-RECONCILE-REVIEW`. It authorizes drafting this appendix and a new independent read-only review of it. It does **not** authorize a root signature, r17h re-render, PREPARE, prefix, FULL1, FULL2, a second freeze, G1 restoration, commit, or push. None of those acts was performed while preparing this appendix.

| Act outside this authorization | Status |
|---|---|
| Root signature | Not authorized; absent. |
| r17h re-render | Not authorized; not performed. |
| PREPARE | Not authorized; not performed. |
| Prefix | Not authorized; not performed. |
| FULL1 | Not authorized; not performed. |
| FULL2 | Not authorized; not performed. |
| Second freeze | Not authorized; not performed. |
| G1 restoration | Not authorized; not performed. |
| Commit | Not authorized; not performed. |
| Push | Not authorized; not performed. |

This appendix is not:

- a root signature or root allocation;
- a wrapper result for `C01-NUMERIC-R17H-FREEZE-02`;
- a second freeze or a retry;
- a G1 restore or rewrite;
- a rename of evidence or a conversion of the direct run into `FREEZE-02`;
- a B1 release or milestone acceptance.

## 2. Executed event

The executed event is `C01-NUMERIC-R17H-FREEZE-01`. `AUTHORIZATION.json` records the direct command:

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python
-I
-B
v25/vectors/generate_m1.py
--freeze-pgnum
--evidence-dir
/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-01/evidence-01
```

The direct invocation archived G1, invoked `generate_m1.py --freeze-pgnum` exactly once against `evidence-01`, and recorded a post-freeze `--check` PASS. `FREEZE-RESULT.json` records `status=PASS`, `exit=0`, and `completed_utc=2026-11-16T23:10:28Z`.

This is a direct generator run with its own authorization, pre-freeze state, archive receipt, evidence, result, comparison, index, and handoff. It is not the accepted `FREEZE-02` wrapper run, and it is not the rejected `r17h-numeric-freeze-rebind-01` wrapper run.

## 3. `FREEZE-02` wrapper status: NOT EXECUTED

The accepted `C01-NUMERIC-R17H-FREEZE-02` package at `.../r17h-numeric-freeze-rebind-02/` was **not executed**. That revision contains exactly its four package files:

| File | Size | SHA-256 | Mode |
|---|---:|---|---:|
| `FREEZE-R17H.py` | 27,291 | `81c456ebb6dfbae9de2fe2613aeb43be64510094a9e9bf10293448a504ef67ed` | `0600` |
| `LITERAL-FREEZE-SPEC.json` | 10,223 | `44ac7008c8c356eee2f01bec133986b88a3c9b19c2a3069c94ad72248cebb47e` | `0600` |
| `ROOT-NUMERIC-R17H-ALLOCATION.REQUEST.json` | 6,316 | `e92e931837aabc89d5004e76b49a9255f3395f1b2b474253b88f364abe279fdc` | `0600` |
| `BUILD-R17H-PACKAGE.py` | 12,473 | `6f9ec7b8667d4650fd5ef4aaa1afc13da077632be526268494ff4ed4d8235a5b` | `0600` |

It contains no `g1-archive/`, no `freeze-01/`, no `owner-home/`, no `FREEZE-R17H-RESULT.json`, no `FREEZE-R17H.stdout`, and no `FREEZE-R17H.stderr`. The allocation request remains `status=AWAITING_ROOT_AUTHORIZATION` and its review pin remains `status=PENDING`; it is a request, not an allocation.

**No `ROOT-NUMERIC-R17H-ALLOCATION.json` exists** for either the executed package or the accepted `FREEZE-02` package. The wrapper's `check_allocation()` gate was therefore never satisfied or exercised. The unexecuted `FREEZE-02` wrapper retains its own unused one-shot/allocation opportunity; it did not run and did not consume an attempt. The executed `FREEZE-01` opportunity is the one whose one-shot is consumed (section 6).

## 4. Artifact pins

All sizes are decimal bytes; hashes are SHA-256 over raw bytes; modes are from `stat`. All listed executed artifacts are regular files, not symlinks.

### 4.1 Required pins

| Artifact | Size | SHA-256 | Mode |
|---|---:|---|---:|
| G1 archive `G1-archive/pg_numeric.json` | 111,716,756 | `b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792` | `0600` |
| New vector `v25/vectors/v6/canonical/pg_numeric.json` | 111,715,893 | `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3` | `0600` |
| Evidence vector `evidence-01/pg-numeric.json` | 111,715,893 | `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3` | `0600` |
| Response transcript `evidence-01/pg-responses.json` | 45,714,577 | `664af09f1619eb0dbd60d684787f1c71c07ec93c969e5187426cafa21dd2c3a1` | `0600` |
| Executed result `FREEZE-RESULT.json` | 2,787 | `e2b3b87891407db75198e0e8030733e43dcb7b73a99f6e0dcf3e4f0b06602436` | `0600` |
| Evidence index `FREEZE-EVIDENCE-INDEX.json` | 3,709 | `8c1da28db39aff0139afef45d3865de327c7dedabccb53bbfb6da5fc01144c72` | `0600` |
| Handoff `HANDOFF-R17H.md` | 5,706 | `bc372c0e05ee6f8904233e814148ad249d9023dddc4751c5a119e91bf46c6ce0` | `0600` |

### 4.2 Supporting pins

| Artifact | Size | SHA-256 | Mode |
|---|---:|---|---:|
| `G1-G2-COMPARISON.json` | 3,146 | `c968a0ebe8514dc1a08571ee167b18f5a97ff23bdfbe2445896c82b4e18efe43` | `0600` |
| `G1-ARCHIVE-RECEIPT.json` | 469 | `f2721fd7891e9eb361e39d5e7b1f1106ba202ac8fbb717eb8f549461f72a4e01` | `0600` |
| `PRE-FREEZE-STATE.json` | 5,845 | `9294e01d689fa3ee92c1bc4223863dab9c233ecc18f2b413f70426513fe2c88e` | `0600` |
| `AUTHORIZATION.json` | 3,445 | `2001bcebdf6f1f58ee710160e1aa283eab3b9e5293793298991c8af6f92a527e` | `0600` |
| `v25/harness/m1_reference_os.py` (35-pin) | 3,289 | `ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5` | `0644` |

`cmp -s evidence-01/pg-numeric.json v25/vectors/v6/canonical/pg_numeric.json` exits 0: the evidence copy is byte-identical to the live vector. The G1 archive is the preserved old byte stream; the live and evidence vectors are the new byte stream.

## 5. 750-file B1 identity: aggregate and single-line delta

The identity was recomputed read-only by loading `v25/gate/source_manifest_b1.json`, adapting its format to `v25-m0-source`, and calling `v25.harness.common.source_identity(..., manifest_path='v25/gate/source_manifest_b1.json')`:

```text
files: 750
new aggregate: 1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9
old aggregate: 23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d
changed rows: 1
```

The single changed row is:

```text
path: v25/vectors/v6/canonical/pg_numeric.json
old:  111,716,756  b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792
new:  111,715,893  2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3
```

The old aggregate was obtained by substituting only the G1 vector record into the current 750-row identity and recomputing the canonical-list aggregate; the other 749 identity rows are identical. This is the freeze's sole 750-file delta. `FREEZE-RESULT.json` and `G1-G2-COMPARISON.json` record the same changed row and the same old/new aggregates.

The 35-row numeric `source_pins.changed` list is a different set. Relative to G1 it contains only `v25/harness/m1_reference_os.py`:

```text
old: 3,056  a85deb9267fcca376289c2a0f0785f245f710c1b1cfbce8d642db7e49f04d7dc
new: 3,289  ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5
```

That drift predates and motivated the freeze; it is already present in both the old and new 750-file aggregates and is not an additional row in the freeze's 750-file delta. `G1-G2-COMPARISON.json` records `source_before_equals_source_after=true` for the new vector.

## 6. Evidence set and one-shot ledger

`FREEZE-EVIDENCE-INDEX.json` has `count=24` and 24 entries. All 24 size/SHA-256/mode triples were recomputed and match. The index covers `AUTHORIZATION.json`, `PRE-FREEZE-STATE.json`, `G1-ARCHIVE-RECEIPT.json`, `G1-G2-COMPARISON.json`, the G1 archive, both freeze logs, all `evidence-01/build/` files, `deterministic.json`, `numeric-result.json`, the numeric server log, the evidence vector and response transcript, the process-image witness, the three seed witnesses, and the live vector.

`FREEZE-RESULT.json`, `FREEZE-EVIDENCE-INDEX.json`, and `HANDOFF-R17H.md` are not inside the index; this appendix pins them separately. One index entry (`v25/vectors/v6/canonical/pg_numeric.json`) is repo-relative while the other 23 are package-relative; it resolves correctly against the worktree root. This is a readability issue, not a missing pin.

Only `evidence-01/` exists under the executed package. There is no `evidence-02/`, no retry directory, and no second-freeze artifact. `FREEZE-RESULT.json` records:

```json
"one_shot": {"authorized": true, "consumed": true, "executed": true, "retry": false, "second_freeze": false}
```

Thus the executed `C01-NUMERIC-R17H-FREEZE-01` one-shot is consumed, with no retry and no second freeze. The unexecuted `FREEZE-02` wrapper did not run and did not consume its own opportunity.

The executed result also records `counts.cases=24,672`, `counts.seed_profiles=3`, `counts.seed_shapes=24,576`, and `equality.cases=true`, `equality.seed_profiles=true`, `equality.response_transcript=true`. `G1-G2-COMPARISON.json` records the same response-transcript SHA-256 `664af09f1619eb0dbd60d684787f1c71c07ec93c969e5187426cafa21dd2c3a1` for G1 and G2, and the same cases SHA-256 `04d3aa935fef95be8a3b0e1e3be71293ab9706df19d990e3956358a012ec3da6` for both. These are the executed result's recorded facts; this appendix does not substitute them for a new functional re-review.

## 7. B1 status and non-claims

**B1 is not released by this appendix.** The executed result records `b1_release=false`, `m1_complete=false`, `milestone_acceptance=false`, and `scope="numeric corpus only"`. `HANDOFF-R17H.md` records that B1 is not released and M1 is INCOMPLETE, and lists the remaining r17h re-render, PREPARE/prefix, FULL1, FULL2, independent review, root sign/apply, and B1 release chain. This appendix does not advance any of those gates.

This appendix does not retroactively create a `FREEZE-R17H-RESULT.json`, does not rename `r17h-numeric-freeze-01` to `r17h-numeric-freeze-rebind-02`, does not rewrite or restore G1, does not convert the direct run into `FREEZE-02`, and does not claim the accepted wrapper ran. It is a reconciliation record for the direct run under the executed `FREEZE-01` authorization.

If root later accepts this appendix, the root act should pin this document's post-write SHA-256, size, and mode; the document deliberately does not self-pin. Root signature remains **absent**:

```text
root_signed: false
root_signed_by: (absent)
root_signed_at: (absent)
```

## 8. Read-only checks used to prepare this appendix

The preparation used only reads and the following read-only checks:

- `stat` and `shasum -a 256` over the required and supporting pins in section 4;
- `cmp -s` between the evidence vector and the live vector;
- recomputation of all 24 `FREEZE-EVIDENCE-INDEX.json` entries, including mode;
- an independent 750-row `source_identity` recomputation, a G1-vector substitution to recompute the old aggregate, and a row-by-row delta (one changed row; 749 identical);
- directory inspection of `r17h-numeric-freeze-01` and `r17h-numeric-freeze-rebind-02` to confirm only `evidence-01` under the executed package, only the four package files under the unexecuted revision, and no `ROOT-NUMERIC-R17H-ALLOCATION.json` or wrapper output;
- JSON field reads of `FREEZE-RESULT.json`, `G1-G2-COMPARISON.json`, `FREEZE-EVIDENCE-INDEX.json`, `HANDOFF-R17H.md`, `AUTHORIZATION.json`, and the unexecuted allocation request.

No `generate_m1.py` run, `--check` run, PostgreSQL start, PREPARE, prefix, FULL1, FULL2, second freeze, G1 restore, commit, or push was performed. These checks support this appendix; they are not a substitute for the separate independent review.

## 9. Self-pin note

This document deliberately does not contain its own SHA-256, size, or mode. The independent review and any root act should compute and pin the post-write values. Any byte change to this document invalidates the review that accepted it.
