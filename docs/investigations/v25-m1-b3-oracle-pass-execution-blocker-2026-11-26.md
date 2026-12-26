# Investigation: v25 M1 B3 Oracle-passed plan blocked at execution

## Summary

Pair-investigator findings and final Oracle synthesis completed 2026-11-26; see `## Investigator Findings`, `## Root Cause`, `## Recommendations`, and `## Preventive Measures`. Final synthesis narrows several preliminary pair claims: the 20:03 export is the first surviving record of the false carrier, not proof that Oracle originated it; the projection failure and final-object SHA mismatch are not causal.

## Symptoms

- The B3 plan was statically reviewed/adjudicated through multiple Oracle rounds and reached `EXECUTABLE_PLAN` / technical-decisions-final status.
- Owner signed G1 for the exact plan SHA, but the first execution slice S0 ended fail-closed with `BLOCKED_B3_READER_PROVENANCE`.
- The blocker was not a runtime failure: it was a mismatch between the plan's assumed provenance carrier and the actual tracked vector structure.

## Background / Prior Research

### PGNUM artifact history (explore probe, 2026-11-26)

- `v25/vectors/v6/canonical/pg_numeric.json`, `v25/vectors/v6/registry/pg_numeric_identity.json`, and `v25/vectors/v6/registry/approval_source.json` all entered Git in commit `9f39dcda53e7a8944279ced86a1204f74e8954c6` (2026-11-23, "v25: preserve incomplete M1/B1 implementation as WIP") and were never modified afterward.
- B1 and B2 manifests pin the same bytes by `(path,size,sha256)`: canonical `2eeb35b9…ee3` / 111,715,893 bytes; identity `295130bf…26bc` / 506,551 bytes; approval source `32ac111a…95f` / 192,872 bytes.
- The identity artifact already had `P_hex`, `target_wire_hex`, `target_capture_id`, `I_reader`, `source_capture_id`, `reference_wire_hex`, `A_hex`, `H_hex`, `N_hex`, `origin`, and related fields in all 32 cases before the B3 plan was written. The canonical artifact already had 24,672 cases with nested `cases[].pg` capture data.
- The B3 plan file itself remained untracked and was written on 2026-11-26, after these artifacts and their pins already existed. Thus the execution blocker was not caused by artifact drift after Oracle review.

### `recorded_raw_snapshot` provenance (explore probe, 2026-11-26)

- The literal term `recorded_raw_snapshot` has zero Git provenance: no commit, branch, stash, or unreachable commit among 428 scanned commits contains it.
- It is absent from the 2026-11-10 B3 preparation artifacts, the 2026-11-11 `v25-m1-b3-source-draft-20261111-01` draft, the earlier 16:28 Oracle export, and `prompt-exports-archives`.
- Earliest observed occurrence: `prompt-exports/oracle-plan-2026-11-26-200304-untitled-chat-7e8d60-1bd5.md` at 2026-11-26 20:03:04, where the term first survives in the Q3 ruling and as `r_cell_provenance="recorded_raw_snapshot"`.
- The term is present in the final B3 plan in five places (plan lines 73, 109, 291, 343, 369). The 20:17 Oracle review object already contained it; 20:18:43 is the final file write after six Medium/Low edits, not necessarily the first insertion time.
- This makes the 20:03 export the first surviving record of the label/assumption rather than a pre-existing artifact field or a private-draft inheritance. Whether Oracle originated the exact identifier or repeated a prompt-side term remains unresolved because the 20:03 input/prompt manifest is missing.

### Oracle review-round provenance (explore probe, 2026-11-26)

- Round 1 (`untitled-chat-526B42`, export timestamp 16:28:03) reviewed the draft plan plus supplied kernel/B2/11-11 excerpts and produced the Q1–Q9 routing skeleton. Its export was later deleted; the surviving pre-integration snapshot shows R-cell provenance still open/conditional, not yet bound to a literal `recorded_raw_snapshot` carrier.
- Round 2 (`untitled-chat-7E8D60`) progressed through several `NOT_READY` static reviews, then `READY_FOR_OWNER_SIGNOFF`, then the 20:03 final adjudication (`oracle-plan-...-200304-...-1bd5.md`) whose item 15 first named the binding as tracked `pg_numeric.json` 内 `recorded_raw_snapshot` and whose writeback list instructed `r_cell_provenance="recorded_raw_snapshot"`.
- The 20:17 final consistency review (`oracle-review-...-201717-...-0b9d.md`) emitted `EXECUTABLE_PLAN`, but explicitly stated it ran nothing and did not verify the object SHA; six Medium/Low edits were then applied, and the owner ultimately signed a different byte-state (`940377d9…`).
- Neither Oracle round mechanically inspected `pg_numeric.json`, `pg_numeric_identity.json`, or `approval_source.json`. They reasoned statically over plan/kernel/excerpts; the first mechanical artifact inspection was post-signing S0.
- The coordinator critique at `docs/reviews/v25-m1-b3-registry-launcher-plan-critique-2026-11-26.md` is not an Oracle round, does not mention the literal term, and states it ran nothing.

## Investigator Findings

### Pair-investigator conclusion (2026-11-26)

Evidence labels below: **F** = directly verified fact in this investigation; **I** = inference from those facts; **U** = unresolved uncertainty. The large vector artifacts are effectively single-line JSON, so their evidence is cited by JSON path plus byte/column offset where useful rather than by ordinary multi-line structure.

**Bottom line (F/I):** the static review pipeline did not "miss an obscure runtime bug." It allowed a false artifact referent to be promoted from an open provenance question into a signed mechanical rule. The exact referent — a `recorded_raw_snapshot` field/pointer inside tracked `canonical/pg_numeric.json` — is first recorded in the surviving evidence in the 20:03 single-lane Oracle adjudication without mechanical validation, was promoted into the plan, and was then first checked after owner G1 because the plan prohibited even S0 before signature. S0's stop was the plan's fail-closed control working as designed. It proves the plan's named carrier is wrong; it does **not** prove that no candidate R-cell provenance exists or that B3 is inherently infeasible.

### 1. Precise causal chain

1. **F — R-cell provenance began as an open/conditional owner decision.** The pre-integration snapshot says P comes from a recorded raw PG snapshot generically (`prompt-exports/v25-m1-b3-registry-launcher-plan-before-oracle-integration-2026-11-26.md:79`), but leaves G6 conditional: if R cells require same-run reader evidence and the corpus lacks a recorded source, B3 stops and the owner decides whether to add a PG18 L3 contact (`:88`, `:262`, `:306`). It contains zero occurrences of `recorded_raw_snapshot`.
2. **F — the critique did not close or validate that question.** The coordinator critique explicitly says no gate/test/compile was run (`docs/reviews/v25-m1-b3-registry-launcher-plan-critique-2026-11-26.md:3`). It discusses PGNUM cost (`:50-52`) and owner decisions (`:68`) but never mentions `recorded_raw_snapshot` or artifact-schema validation.
3. **F — the second-round reviews remained static and excerpt-limited.** The 17:19 review says it ran no gate/compile/test and checked kernel/B2 anchors only “按上下文给出的摘录” (`prompt-exports/oracle-review-2026-11-26-171931-untitled-chat-7e8d60-a929.md:9`); it specifically asked for an S0 coordinator comparison of kernel §9 and adjudication §7 for R cells (`:123-134`). The 19:29 review could not even see the revised plan (`prompt-exports/oracle-review-2026-11-26-192905-untitled-chat-7e8d60-9d11.md:3-7`). The 19:34 review marked the PGNUM provenance item solved because S0 would judge it (`prompt-exports/oracle-review-2026-11-26-193403-untitled-chat-7e8d60-72fc.md:23`), while repeating that required source/manifest facts were statically unconfirmable (`prompt-exports/oracle-review-2026-11-26-193403-untitled-chat-7e8d60-72fc.md:5`). The 19:39 `READY_FOR_OWNER_SIGNOFF` review again says no gate/test was run and some source facts could not be confirmed (`prompt-exports/oracle-review-2026-11-26-193932-untitled-chat-7e8d60-be04.md:5`).
4. **F — the 20:03 adjudication is the first surviving record of the exact false carrier.** That export contains no input/selection/context file list. It opens by saying “我没有运行任何东西” and that the Oracle could not confirm kernel §9 PGNUM original text, `process_io` visibility, esbuild path, or B2 manifest state (`prompt-exports/oracle-plan-2026-11-26-200304-untitled-chat-7e8d60-1bd5.md:5`). It nowhere mentions `pgnum-cases.schema.json`, `v25/vectors/v6`, `registry/pg_numeric_identity.json`, `approval_source.json`, or any vector structure. Nevertheless row 15 rules: “R 格绑定 tracked `pg_numeric.json` 内已录制的 raw PG token（`recorded_raw_snapshot`）” and prescribes only a future S0 mechanical check (`:27`); B-18 instructs `r_cell_provenance="recorded_raw_snapshot"` (`:134`).
5. **F — the term was not inherited from the drafts or earlier reviews in the available evidence.** Manual byte counts in this investigation found zero occurrences in the 2026-11-10 preparation directory (29 files), the 2026-11-11 source-draft directory (223 files), the pre-integration snapshot, the critique, and the 17:19/19:29/19:34/19:39 exports. The first available occurrence is the 20:03 export (2 occurrences), followed by the 20:17 review (1) and the final plan (5: lines 73, 109, 291, 343, 369).
6. **F — the final plan converted the owner gate into a mechanical rule.** Compare pre-integration `:88`/`:306` with final plan lines 73, 109, 116, 291, and 369: G6 is now `resolved-by Q3`, no longer waits for an owner route choice, and the receipt fixes `r_cell_provenance` to `recorded_raw_snapshot`.
7. **F — the 20:17 `EXECUTABLE_PLAN` review affirmed the integration without grounding it.** It says `EXECUTABLE_PLAN` (`prompt-exports/oracle-review-2026-11-26-201717-untitled-chat-7e8d60-0b9d.md:3`) but also “没有运行任何东西,也没有核对 SHA `2158a5f5…`” (`:5`). Its only use of the term is the statement that B-6 was “已落实” because `recorded_raw_snapshot` and the stop code appeared in the text (`:16`). It contains no mention of `pgnum-cases.schema.json`, vector structure, `pg_numeric_identity.json`, or `approval_source.json`; it even says R1–R9 content was not seen (`:50`).
8. **F — the signed byte-state was post-review.** The plan records the 20:17 object as SHA `2158a5f529f2396c14eb7dd8b5b350b77e5389bb500a698276e8342f40767f97` and says six Medium/Low edits were then merged (`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-26.md:12`). The current/signed plan SHA is `940377d9e8dcffce91129cf2a0404c71b2c15cf570a5cb63252e0253b4e5e2b7` (verified locally; also `prompt-exports/v25-m1-b3-s0-20261126-01/b3_authorization.json:21-24`). This did not create the bad referent — the 20:17 review already saw it — but it means the final bytes were not mechanically re-adjudicated as a whole.
9. **F — the first mechanical artifact check was deliberately post-G1.** The plan says no implementation action, including S0, may occur without the signature (`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-26.md:59`, `:363`). G1 was recorded at 12:29:11Z for S0 only (`prompt-exports/v25-m1-b3-s0-20261126-01/b3_authorization.json:10`, `:26`, `:41`); the mechanical provenance supplement was created at 12:49:57Z (`prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:30`).
10. **F — S0 stopped exactly on the predeclared fail-closed condition.** The S0 record reports no S1 or implementation (`prompt-exports/v25-m1-b3-s0-20261126-01/s0_review_record.md:8-12`), finds the literal carrier absent, zero pointer-like keys, and zero candidate hex-token occurrence in canonical `pg_numeric.json` (`:16-22`), and concludes this is not a `BLOCKED_B3_SCOPE` finding because kernel line 1398 assigns I readback to a later SQL gate (`:24`). The supplement records the same machine result at `prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:21-28` and `prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:1356-1373`.

**Inference (I):** the escape was not a single reviewer “overlooking” a visible contradiction. It was a process composition: an open provenance question was closed by a plausible but invented label; all review layers treated textual closure as consistency; no pre-signoff step mechanically resolved the label; and the plan intentionally deferred falsification to S0/S1. The stop was therefore both expected control behavior and evidence of a validation-scope defect.

### 2. Mechanical artifact census

Read-only streaming/counting checks were run locally; no database, network, Git write, or implementation action was performed.

#### 2.1 No artifact drift

- B1 and B2 manifests pin identical bytes for the four relevant artifacts: canonical `pg_numeric.json` SHA `2eeb35b9…`, size 111,715,893 (`v25/gate/b1_identity_manifest.json:1422-1424`; `v25/gate/b2_identity_manifest.json:1449-1451`); `approval_source.json` SHA `32ac111a…`, size 192,872 (`b1:1457-1459`; `b2:1484-1486`); `bootstrap_approval_source.json` SHA `b8f9c498…`, size 35,626 (`b1:1462-1464`; `b2:1489-1491`); and `pg_numeric_identity.json` SHA `295130bf…`, size 506,551 (`b1:1467-1469`; `b2:1494-1496`).
- Local recomputation matched those exact hashes/sizes. `git log` for the vector artifacts shows only `9f39dcd` (“v25: preserve incomplete M1/B1 implementation as WIP”), and `git show HEAD:v25/vectors/v6/canonical/pg_numeric.json` has the same SHA-256 and byte count as the worktree file. This eliminates post-review artifact drift.

#### 2.2 Actual schema/artifact layout

- `v25/vectors/v6/pgnum-cases.schema.json` is effectively one long line. Its `numeric_pair`/`invalid_source` variants require top-level keys `id,kind,family,codec,entry,source,pg,python_view,reference_hex,approval_applicability`; nested `pg` requires `descriptor_hex,server_version_num,status,wire_hex,text_hex,sha256,sqlstate,wrapped_wire_hex,descriptor_span` (`pgnum-cases.schema.json:1`, `wire_hex` at byte offset 826, `approval_applicability` at 111). Its `approval_matrix` variant requires `token,source_capture_id,target_capture_id,A_hex,reference_wire_hex,reference_descriptor_hex,H_hex,N_hex,P_hex,target_wire_hex,D,I,I_reader,reference_fixture_closed_before_target,methods` and related metadata (`approval_matrix` at byte offset 5779; `reference_wire_hex` at 9440; `source_capture_id` at 9542; `target_capture_id` at 9641). `recorded_raw_snapshot` is absent.
- Canonical streaming census of `v25/vectors/v6/canonical/pg_numeric.json`: 24,672 cases total — 24,647 `numeric_pair` and 25 `invalid_source`; every case has the same ten top-level keys listed above; every `pg` object has the nine keys listed above; all 24,672 have `approval_applicability="separate_registry_matrix_not_inferred_from_numeric_pair"`; there are zero `capture_id` keys and zero occurrences of `recorded_raw_snapshot`.
- Registry census of `v25/vectors/v6/registry/pg_numeric_identity.json`: 32 `approval_matrix` rows; 16 rows have `origin="R"`; origin/digest combinations are exactly `O/H=8`, `O/P=8`, `R/H=8`, `R/P=8`; eight distinct token values are `1`, `1.0`, `-0.0`, `1e-5`, `1e16`, `1.25`, plus extra `1.2300` and `0.123456789012345678901234567890`; every row has the same 28 fields including `A_hex,H_hex,N_hex,P_hex,reference_wire_hex,reference_descriptor_hex,target_wire_hex,source_capture_id,target_capture_id,I,I_reader`.
- In all 32 identity rows `reference_fixture_closed_before_target` is boolean `true` and `I == I_reader`. There is exactly one distinct `source_capture_id` (`reference-43eb…36ea`) and one distinct `target_capture_id` (`target-7663…83d87`). The artifact metadata declares `primary_cells=24`, `primary_accept=16`, `primary_reject=8`, `extra_cells=8`, and 13 named negative cases. A status-derived census reproduces 24 primary first-six-token rows with 16 accept / 8 reject; the 8 extra rows are rejects.
- Decoding `registry/approval_source.json`'s hex payload yields 32 rows whose IDs exactly match the identity rows; 16 are R rows; every row's `source_capture_id` equals the outer capture id; and every row's `A_hex` exactly matches the corresponding identity row. The outer `digest` equals SHA-256 of the decoded source bytes. Thus candidate provenance data does exist, but in registry/approval-source artifacts and fields, not in the plan-named canonical field.
- For the 16 rows whose constructor/method outcomes are all accepted, `H=N=P` full-byte equality holds, `D == pin_digest == SHA256(P)`, `reference_descriptor_hex == P_hex`, and `I == I_reader`. This strengthens the inference that the registry artifacts are meaningful provenance candidates; it does not by itself prove they satisfy every kernel lifecycle requirement.

#### 2.3 No join from R cells back to canonical `pg_numeric.json`

- Zero registry case IDs intersect canonical case IDs. Canonical has no `token`, `source_capture_id`, `target_capture_id`, or `capture_id` keys. Neither the single source capture id nor the single target capture id occurs as a substring in canonical.
- There is exact lexical overlap between some registry token strings and decoded canonical `reference_hex` values: among the primary six only `1`, `1.0`, and `1.25`; the two extra token strings `1.2300` and `0.123456789012345678901234567890` also occur. These are bare numeric lexemes, not join keys. Crucially, zero registry `reference_wire_hex` or `target_wire_hex` values join to canonical `pg.wire_hex` even when comparing the same lexical token. S0 independently found zero occurrence of all candidate `A/H/N/P/reference/target` hex tokens in canonical (`prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:1364-1373`).
- Therefore the correct statement is not merely “the field is misspelled.” The plan chose the wrong artifact as carrier and invented a field/pointer name; the actual approval-matrix provenance is structurally separate from the canonical numeric-pair corpus.

#### 2.4 Additional artifact-documentation inconsistencies

- `registry/pg_numeric_identity.json` embeds hyphenated artifact names `approval-source.json` and `bootstrap-approval-source.json` (`pg_numeric_identity.json:1`, first hyphenated path at byte offset 37), but the tracked files use underscores (`approval_source.json`, `bootstrap_approval_source.json`). S0 also recorded this mismatch and noted that the cryptographic SHA nevertheless matches (`prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:7-18`).
- `v25/vectors/v6/index.json` explicitly maps the approval case IDs to `registry/pg_numeric_identity.json` and lists the approval-source files (`index.json:1`, columns 577214 and 578663), but its canonical entry is stale: it records size 111,716,756 and SHA `b174de1d…`, whereas the actual/pinned canonical file is 111,715,893 bytes and SHA `2eeb35b9…` (`index.json:1`, column 575063; compare manifest lines above). The canonical artifact did not drift; the index was inconsistent when introduced. This is a real documentation/artifact inconsistency, although there is no evidence the Oracle rounds used the index.

### 3. Normative vocabulary made the false label plausible, but did not define it

- Kernel §9 requires capture of a same-shot raw JSONB snapshot at the FromSql boundary (`docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1386`) and requires A/D/H/N/P/I separation plus independent approval source for reader-derived input (`:1388`). It names `pgnum-cases.schema.json`, `canonical/pg_numeric.json`, `registry/pg_numeric_identity.json`, and `v5-applicability.json` as v6 artifacts (`:1394`), assigns I readback to a later SQL gate (`:1398`), says A2/A4/B3 replay the same complete corpus (`:1402`), and describes the reader-approved positive control using a reference fixture lifecycle and actual reader verification (`:1404`). It never contains `recorded_raw_snapshot`.
- The adjudication defines A, D, H, N, P, S(P), I (`docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md:57`), requires independent approval snapshots and says approval snapshots and `RawJsonbSnapshot` use different types (`:66`), defines the approval matrix (`:92-109`), and names the same four v6 files but not the two approval-source files (`:115`).
- `RawJsonbSnapshot` really is a Rust type: an immutable JSONB wire snapshot sharing one response's exact spans (`v25/rust/crates/pump/src/canonical.rs:784-797`). This makes a compound like “recorded raw snapshot” sound plausible. But neither the Rust type nor the kernel phrase defines a vector field named `recorded_raw_snapshot`; adjudication line 66 explicitly separates approval snapshots from that type.

### 4. S0 design intent: deliberate falsification control, unintended false premise

Facts supporting deliberate control design:

- The final plan warns that it is static, not authorization, not PASS, and not evidence that any gate/compile/test ran (`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-26.md:3`).
- It says Q3/Q6/Q7/Q8 were converged by a single-lane static ruling and bound to S0/S1 falsification probes (`:36`, `:51`, `:62`, `:377`, `:400`).
- S0 explicitly includes kernel §9 excerpting and R-cell pointer mechanical checking (`:270`), the risk table predeclares `BLOCKED_B3_READER_PROVENANCE` (`:317`), the PGNUM matrix uses the missing pointer as a failure condition (`:343`), G6 maps it to the stop code (`:369`), and the plan still lists R-cell provenance among “待核未知” to be established by S0/S1 (`:392`).
- The owner authorization itself records clause (e): Q3/Q6/Q7/Q8 are single-path static adjudications falsified by S0/S1 probes (`prompt-exports/v25-m1-b3-s0-20261126-01/b3_authorization.json:2-8`).

Conclusion (I): using S0 as a falsification probe was intentional. The false field/artifact binding was not intentional; it was an unresolved assumption that the control was meant to test. Thus H4 is true, but it does not excuse the validation-scope gap: the control fired only after the owner spent a signature cycle because G1 was sequenced before even read-only S0.

### 5. Narrow referent audit

Scope: only existing-artifact/source referents explicitly relied on by the B3 plan's PGNUM/reuse/registry/attestation assertions; not a broad audit of the whole plan. Results:

- `recorded_raw_snapshot`: zero occurrences in `pgnum-cases.schema.json`, canonical `pg_numeric.json`, `pg_numeric_identity.json`, `approval_source.json`, and `bootstrap_approval_source.json`. This is the only clear zero-hit existing-artifact assertion found in the narrow audit.
- Positive existing-source referents checked and found: `RawJsonbSnapshot` (`v25/rust/crates/pump/src/canonical.rs:787`), `run_once` (`v25/rust/crates/pump/src/process_io.rs:388`), `LeaseObservation` (`v25/rust/crates/pump/src/clock.rs:173`), `HostDb` (`v25/rust/crates/pump/src/db.rs:809`), `DbResponse` (`v25/rust/crates/pump/src/db.rs:712`), `CompactValue` (`v25/rust/crates/pump/src/canonical.rs:270`), `schema::Value` usage (`v25/rust/crates/pump/src/line_json.rs:437`), `match_pin`/`match_tool` (`v24/host/registry.py:464`/`v24/host/registry.py:437`), `ApprovedAdapter`/`ApprovedTool` (`v24/host/registry.py:97`/`v24/host/registry.py:169`), `planned_M1` in the M0 attestation schema, and actual registry fields `source_capture_id`, `target_capture_id`, `reference_wire_hex`, `I_reader`.
- Names such as `PreparedExecution`, `spawn_prepared`, `r_cell_provenance`, `artifact_attestation_m1.schema.json`, `b3_build_profile.json`, `trust_root_kind`, `w2a`, and `w2b` are absent from existing sources/vectors but are forward-defined B3 artifacts/schema, not false claims about pre-existing referents. They were excluded from the defect class.
- Caveat: this was intentionally narrow. It does not prove no other ungrounded referents exist elsewhere in the plan.

Evidence-quality caveat inside S0 itself: the supplement's machine summary says `a_equals_p_rows: 0` (`prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:1357`) and every row has `a_equals_p:false` (first row at `prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:139`), yet its narrative says “A_hex equals P_hex in all rows” (`prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:110`). Independent census confirms A_hex differs from P_hex in all 32 rows, while H/N/P relations vary by accepted/rejected cell. This does not change the stop trigger, but it shows narrative prose around mechanical evidence also needs consistency checks.

### 6. Hypothesis assessment

- **H1 — validation-scope/process gap: supported; necessary.** Every relevant Oracle/critique round was explicitly static. The 20:03 ruling did not run anything and did not even claim artifact/schema visibility; the 20:17 verdict did not run anything or verify the reviewed SHA. A trivial byte search or schema census would have refuted the exact carrier before signature. The first mechanical check was deliberately sequenced after G1. This is the central necessary process cause.
- **H2 — artifact/schema ambiguity: supported as a contributing cause, not as a sufficient explanation.** The similar names `pg_numeric.json`/`pg_numeric_identity.json`, the omission of approval-source files from kernel/adjudication file lists, hyphenated-vs-underscore artifact metadata, the stale canonical entry in `index.json`, and the real `RawJsonbSnapshot`/“raw JSONB snapshot” vocabulary all made the false label plausible. But the correct structure was mechanically documented in the small schema and index; the exact field name was not merely a confusion between two real fields. The error is both wrong-artifact conflation and ungrounded field fabrication.
- **H3 — governance/evidence-flow gap: standing auditability risk, not proven as a direct cause.** `prompt-exports/` is gitignored (`.gitignore:21`), the Round-1 export is absent, the 20:03/20:17 exports contain no input manifests, the plan calls temporary exports private evidence (`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-26.md:12`), and ordinary ignored-file search does not surface those exports. The huge one-line vectors are not human-reviewable as text. A same-day worktree-projection failure involving private B3 source-draft paths was documented before the review rounds (`docs/investigations/repoprompt-context-builder-worktree-projection-2026-11-26.md:11-16`, mtime 15:20), but final Oracle synthesis classifies it as a same-day unrelated evidence-visibility event: the affected drafts did not contain the term and were not the R-cell carrier. The broader private-export auditability factors remain standing risks. However, H3 is not necessary for the error: the small tracked schema/index and simple byte counts were available, and the 20:03 export's own problem was that it made a factual ruling without using them.
- **H4 — S0 is fail-closed control working as designed: supported, with qualifications.** S0 did no implementation, no Git writes, no DB, no network, and no S1 probes (`prompt-exports/v25-m1-b3-s0-20261126-01/s0_review_record.md:53-55`) and stopped before downstream cost. It was not an execution regression. Qualifications: it fired after owner signoff; it proved the plan's required pointer/field wrong, not that R-cell provenance is absent or B3 impossible; and it caught the issue only because the plan author happened to encode a mechanical check for this exact risk.

### 7. Necessary causes, contributing causes, and eliminated explanations

**Necessary causes of the exact observed pass-then-block sequence**

1. **N1 (F): a false structural referent entered the plan** — `canonical/pg_numeric.json` + `recorded_raw_snapshot` does not exist and has no join to R cells.
2. **N2 (F): no pre-signoff mechanical referent validation occurred** — all review rounds were static, and the exact term was treated as textual closure.
3. **N3 (F): the first mechanical check was sequenced after owner G1** — the plan forbade even S0 before signature.
4. **N4 (F): S0 contained a fail-closed probe for that condition** — without it, the false premise might have proceeded into implementation rather than producing the observed clean stop. N4 explains the catch, not the escape.

**Contributing causes**

- **C1 (I):** conversion of an owner-open question into a “resolved-by” mechanical rule created a strong incentive to name a concrete carrier before proving it.
- **C2 (F/I):** artifact/schema vocabulary and layout were genuinely ambiguous in the ways enumerated under H2.
- **C3 (F):** review evidence was weakly auditable: missing Round-1 export, no input manifests in answer exports, private ignored prompt-exports, one-line giant artifacts.
- **C4 (F):** the 20:17 verdict applied to a pre-edit abbreviated object and did not verify even that SHA; final signed bytes were later.
- **C5:** the same-day Context Builder/worktree projection failure is not treated as causal. It involved source-draft paths that did not contain the false term and is not evidence of a missing Oracle input for this defect.

**Eliminated or weakened explanations**

- **Artifact drift after review: eliminated.** B1/B2 pins, local hashes, HEAD content hash, and single-commit vector history all agree.
- **Runtime/execution failure: eliminated.** S0 was read-only; no S1 probe or implementation started.
- **Term inherited from B3 drafts/critique/earlier visible reviews: eliminated for available evidence.** Zero occurrences before the 20:03 export in the checked draft/review population.
- **No candidate provenance exists at all: eliminated.** R rows, A/source capture/digest/revision, closure flags, I/I_reader, and approval-source payload exist in registry artifacts. Whether they satisfy the full kernel lifecycle contract remains a separate question.
- **S0 stopped because kernel §9 positively required B3-local live PG/reader execution: eliminated as the filed trigger.** S0 explicitly set `kernel_requires_b3_live_pg_or_reader=false` based on line 1398 (`prompt-exports/v25-m1-b3-s0-20261126-01/kernel9_r_cell_provenance_audit_supplement.json:21-28`). Residual contract tension remains because lines 1386/1404 use same-shot/reference-reader lifecycle language.
- **A deliberate falsification seeding or malicious edit: no evidence.** The evidence supports accidental reification of plausible vocabulary, not intent.

### 8. Remaining uncertainties

1. **U — exact Oracle input selection:** the 20:03/20:17 exports do not declare input manifests. We can prove what the exports fail to mention and what they statically disclaim, but not reconstruct every file actually loaded unless chat/session input records exist elsewhere.
2. **U — whether replaying the recorded registry provenance can satisfy kernel §9 without any B3 live-reader component:** line 1398 favors deferring I readback to a later SQL gate, while lines 1386 and 1404 preserve same-shot/reference-lifecycle requirements. This affects the corrective plan but not the cause of this stop.
3. **U — exact pre-edit object bytes `2158a5f5…`:** the current file is the signed `940377d9…` bytes; the reviewed pre-edit object is not available as a separate tracked artifact in this worktree.

### 9. Recommended process corrections

1. **Add a pre-signoff referent gate.** Any plan assertion naming an existing file, artifact, JSON field, Rust type/function, schema branch, or rejection reason must pass a scripted referent audit before `READY_FOR_OWNER_SIGNOFF`/`EXECUTABLE_PLAN`. Output should be machine-generated `(token,kind,path,exists,count,first_location,classification)` rows; future/planned names must be explicitly classified as `forward_defined`, not silently zero-hit.
2. **Separate verdict vocabulary.** Use `STATICALLY_CONSISTENT` for document-internal consistency and reserve `EXECUTABLE_PLAN` for plans whose factual referents and object SHA have been mechanically grounded. At minimum require verdict subtitles to state `ungrounded_static_consistency` when no artifact checks ran.
3. **Do not convert an owner gate into a mechanical rule without grounding the rule.** The conversion commit/edit should carry the machine evidence for the new rule's referent in the same review packet.
4. **Move read-only falsification before signature where possible.** G1 can authorize mutation/implementation, but read-only artifact/schema audits should not require owner approval. If governance requires signature anyway, label the signature as authorization-to-inspect, not approval of an executable plan.
5. **Require Oracle answer exports to include an input manifest.** Export exact selected files/slices/codemaps, whether giant artifacts were mechanically inspected, and which commands/scripts were run. “No input manifest” should itself be a review completeness defect for factual adjudications.
6. **Make giant-vector summaries first-class tracked evidence.** Keep small generated census/summary files (counts, keys, joins, hashes) beside or derivable from the vectors, with deterministic regeneration commands. Do not require reviewers to read one-line 111 MB JSON manually.
7. **Repair artifact metadata inconsistencies or register them as deviations.** Specifically reconcile `index.json`'s stale canonical pin and the hyphenated `approval-source.json`/`bootstrap-approval-source.json` metadata versus underscore tracked filenames, or explicitly document the canonical mapping.
8. **For any corrected B3 revision, do not edit the signed plan in place.** Re-point R-cell provenance to the real carriers only after a contract decision: candidate carriers are `registry/pg_numeric_identity.json` rows plus `registry/approval_source.json`/`bootstrap_approval_source.json`; separately decide how the later SQL/I-readback obligation is handed off. A new SHA requires new G1.
9. **Preserve S0-style fail-closed probes.** They worked. Improve them by making narrative claims machine-checked against the accompanying JSON facts, avoiding incidents like the supplement's incorrect `A_hex equals P_hex` prose.
10. **Treat missing private exports as auditability failures.** If an Oracle round is cited as provenance, its export or a hash-plus-content summary should survive in the evidence pack; otherwise later reviewers cannot distinguish input absence from reviewer error.

## Investigation Log

### Phase 1 - Initial assessment
**Hypothesis:** Static Oracle review validated internal consistency and contract interpretation but did not mechanically validate the plan's factual assumptions against the actual tracked vector artifacts.
**Findings:** Initial execution evidence shows the literal `recorded_raw_snapshot` carrier assumed by the plan is absent, while related provenance data exists under different tracked artifacts/fields.
**Evidence:** `prompt-exports/v25-m1-b3-s0-20261126-01/s0_review_record.md`; `kernel9_r_cell_provenance_audit_supplement.json`; B3 plan lines 73/109/317/343/369.
**Conclusion:** Needs investigation.

### Phase 2 - Context Builder initial assessment
**Hypothesis:** The root cause is compositional: validation-scope gap plus artifact/schema ambiguity, with the S0 stop acting as the intended fail-closed control.
**Findings:** Context Builder/Oracle initial assessment supports H1 (validation-scope/process gap) and H4 (S0 control worked), partly supports H2 (naming/documentation ambiguity), and does not support H3 as the direct cause because the small tracked `pgnum-cases.schema.json` already documents the real structure. It identifies three necessary causes: false structural assertion entered the plan; no referent check before signature; first mechanical check was sequenced after signature. It also notes the possible splice vocabulary (`RawJsonbSnapshot`, “raw JSONB snapshot”, “录制的 raw PG token”) and file-name similarity as plausibility contributors.
**Evidence:** context_builder chat `v25-m1-b3-orchestrated-e-219CAA`; export `prompt-exports/oracle-question-2026-11-26-220631-v25-m1-b3-orchestrat-ef8f.md`, SHA-256 `7e8c3cff89477a1d3644c4fbd4cae3844ce77392c735a206b0b0edce03d40043`.
**Conclusion:** Preliminary; requires pair verification of Oracle inputs, actual artifact census, and process-level causal chain.

### Phase 4 - Final Oracle synthesis
**Hypothesis:** The pair report was directionally correct but needed narrower causal language and fewer process corrections.
**Findings:** Oracle accepted H1/H4 and H2-as-contributing, but required four corrections: separate escape causes from detection causes; use "first surviving record" rather than "Oracle introduced" until the 20:03 input manifest is recovered; treat candidate registry provenance as unresolved under kernel §9 rather than usable provenance; remove the projection failure and final-object SHA mismatch from the causal chain. It prioritized referent audit, verdict vocabulary separation, automated input manifests, and machine-consistent S0 evidence as the core anti-recurrence measures.
**Evidence:** Oracle export `prompt-exports/oracle-chat-2026-11-26-224044-v25-m1-b3-orchestrat-c40c.md`, SHA-256 `2eb6f68e2bfc27aff54e0d03b770b65426edbad8293c285d7634d8dc808b4302`.
**Conclusion:** Confirmed with narrowed language; final sections below use the adjudicated formulation.

## Root Cause

**Immediate cause:** the signed plan required R cells to point to a `recorded_raw_snapshot` field inside tracked `canonical/pg_numeric.json`. No such field, capture id, case-id join, or hex-token join exists there. Candidate R-cell data exists in `registry/pg_numeric_identity.json` and the approval-source artifacts; its sufficiency under kernel §9 remains unresolved.

**Systemic cause:** every relevant review round was static and accepted the rule as grounded because the rule and its stop code appeared in the text. No step before signature checked the named carrier against the tree. Review accepted deferral of that check to S0 but still issued `EXECUTABLE_PLAN`, and the 20:03 ruling hardened a conditional premise already present in the pre-integration draft into a specific carrier. S0, which the plan had declared for this risk, detected the false premise before implementation.

**Not causal:** artifact drift, runtime failure, the final-object SHA mismatch, and the Context Builder projection failure on `source-draft-*` files. The final-object SHA mismatch is evidence-hygiene relevant but not causal because the false carrier was already present in the reviewed pre-edit object. The projection failure involved drafts that neither contained the false term nor served as the R-cell carrier.

**Causal classification:**

- Necessary for the erroneous plan passing review: (N1) a nonexistent artifact/field referent was written as a resolved mechanical rule; (N2) no pre-signoff mechanical referent or relationship check was performed.
- Sequencing condition affecting cost, not correctness: (N3) even read-only S0 was gated behind owner G1. The owner authorization did disclose that Q3/Q6/Q7/Q8 were static adjudications subject to S0/S1 falsification.
- Detection mechanism: (N4) S0's predeclared fail-closed probe explains the clean stop, not the review escape.
- Contributing causes: conversion of the owner-open G6 question into `resolved-by Q3`, plus naming/vocabulary ambiguity around `pg_numeric.json`, `pg_numeric_identity.json`, raw JSONB snapshots, and `RawJsonbSnapshot`.
- Standing auditability risk, not direct cause: missing Round-1 export, absent Oracle input manifests, ignored private evidence, and giant one-line artifacts.

## Recommendations

1. **Add a mandatory pre-signoff scripted referent audit.** Any plan assertion naming an existing file, artifact, JSON field, Rust type/function, schema branch, artifact relationship, or rejection reason must produce machine-generated `(token,kind,path,exists,count,first_location,classification)` evidence before `READY_FOR_OWNER_SIGNOFF` or `EXECUTABLE_PLAN`. For rules carrying stop codes, dry-run the read-only mechanical check where possible; validate the claimed relationship, not merely token existence.
2. **Separate verdict vocabulary.** Use `STATICALLY_CONSISTENT` for document-internal consistency and reserve `EXECUTABLE_PLAN` for plans whose factual referents are mechanically grounded. Until then label factual assumptions `ASSUMED_UNVERIFIED`; only evidence-backed items may be labeled `VERIFIED`.
3. **Automate Oracle input manifests.** The export/send tooling should record selected paths, sizes, hashes, slices, and commands/mechanical checks, plus explicit “not seen” declarations for load-bearing files. This should be automatic rather than dependent on manual reviewer prose.
4. **Preserve fail-closed probes, but make their narratives machine-consistent.** S0 worked. Future probes should generate narrative claims from machine fields or validate prose against the accompanying JSON facts, preventing incidents like the supplement's incorrect `A_hex equals P_hex` prose.
5. **Treat corrected B3 planning as a follow-up constraint, not a preventive measure.** Do not edit the signed plan in place. Re-decide the kernel lifecycle question first; only then point R-cell provenance to candidate carriers such as `registry/pg_numeric_identity.json` plus `approval_source.json`/`bootstrap_approval_source.json`, with an explicit join/pointer scheme. A new SHA requires new G1.

## Preventive Measures

- Prefer deterministic read-only census/summary scripts for giant vectors, with output hashes included in review packets, rather than adding more pinned tracked bytes solely for review convenience.
- Register artifact metadata inconsistencies such as the stale canonical entry in `v25/vectors/v6/index.json` and hyphenated versus underscore approval-source filenames as deviations; do not mutate B1/B2-pinned bytes merely for cleanup.
- Preserve any Oracle export cited as provenance, or at minimum a durable SHA-plus-excerpt summary. Missing exports reduce auditability but should not by itself create a new failure category.
- Keep private evidence access boundaries intact; do not weaken `.gitignore` or evidence privacy merely to make review easier. Use manifests and hashes to make private evidence auditable without exposing it.
- Require unresolved input questions to remain visibly unresolved in verdict text; a planned future probe must not be presented as an already-grounded fact.
