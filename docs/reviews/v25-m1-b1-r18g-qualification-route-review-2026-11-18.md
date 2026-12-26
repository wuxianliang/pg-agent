# r18g E11 RSS4 source qualification route — independent planning review

Date: 2026-11-18. Verdict: **ROUTE IDENTIFIED; NOT READY FOR SEAL/PREPARE/LAUNCH**. B1 UNVERIFIED; M1 INCOMPLETE. The user approved the E11 2→4 GiB amendment and continuation; this report does not ask for that approval again. It reviews dependencies, not the completed successor package or runtime acceptance.

Scope: read-only inspection and this report only, finalized with coordinator evidence on 2026-11-19 (requested filename retained). No production edit, qualification execution, seal creation, PREPARE, launch, packing, PG/provider, expensive test, or delegation. The coordinator's changes/tests are not this reviewer's work.

**Prioritized next steps / blockers:**

1. **Resolve the live frozen-source predicate conflict before release** (§4). E11 targeted controls and private exact inverses now pass, but `rebase_facts()` still accepts only the old design append and otherwise exact old691 rows. The current two-file candidate remains blocked at this runtime predicate; any repair must be named, reviewed and included in the final source identity.
2. **Finish source qualification** (§§2–3): derive r18g scripts from r18d, consume the new E11 seal, capture/check actual B1Inputs using verified r18f external/Python bindings, issue a fresh original bounded R4 receipt, and adjudicate exactly seven domains. No whole-finite/full-R4 rerun.
3. **Build/review a fresh prefix package, then obtain its actual independent/root acceptance before FULL1** (§5). Use r17h's prefix template with new source qualification and r18f's device joins. Never inherit old prefix PASS by changing its aggregate wrapper.
4. **Space is an execution blocker, not archive eligibility evidence.** Coordinator reports ~11.8 GB free, below even the historical prefix admission total 14,141,943,808 B (=13 GiB + prefix R 183,300,096 B), and FULL1 total 16,436,834,304 B. Recompute applicable R and measure fresh F before execution. The capped 2,500-file archive probe establishes no eligibility; historical-only references observed so far do not establish transitive absence. Validation-preparation is live and retained. No disk probe was repeated here.

## 1. Identities and evidence boundary

All paths below are relative to `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d` (`ROOT`). Bound worktree: `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`; branch `v25/m1-b1-closeout-2026-11-15`; HEAD `324ca7396b7f72ce5de8555766162bed618a630f`.

Aliases used for exact paths:

- `C = prompt-exports/v25-m1-b1-3gib-c01-20261114-01`
- `REV = C/dp2-v6/revisions`
- `D = prompt-exports/v25-r18d-build-20261118-01`
- `F = prompt-exports/v25-r18f-build-20261118-01`
- `QD = REV/r18d-source-refresh-01/qualification`
- `QF = REV/r18f-device-refresh-01/qualification`
- `LF = REV/r18f-full1-release-01/lanes/full1`
- `V = prompt-exports/v25-m1-b1-validation-preparation-20261113-01`
- `P3 = C/source-qualification/f07-sourcequal-v3`

Read the requested E11 proposal and bootstrap diagnostic, plus actual historical scripts and consumed lane inputs. Independently ran only a read-only `b1_source_identity(root=ROOT)`/AST/hash inspection under installed venv `-I -B`: **752 rows**, aggregate `336d6fa75979441b4e3f0277a45be05f9ce7627c23e3bf9a6fda5aa6508a60e0`; against QF source, added/removed none and changed exactly design + `v25/harness/m1_a4_suite.py`. Historical aggregate `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e` remains historical.

Suite is 87,594 B / `342368ca8eb23dd73e63072ed3c2c3d1128bcb3d303287196f4752f250e211d3`. Regression is 27,337 B / `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. Independent AST byte slices remain:

| Function | Bytes | SHA256 |
| --- | ---: | --- |
| `run_prior` | 1550 | `03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568` |
| `run_a4` | 1569 | `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2` |
| `_request_bytes_equal` | 713 | `564593d46c7434246a0273b6ee5f6fd4cb47ee17ed45535269450b541863929b` |

Final evidence is `prompt-exports/v25-m1-b1-r18g-e11-qualification-20261118-01` (`E11`). Read its final receipts and independently rehashed all **137** `LOCAL-E11-QUALIFICATION.json` members: zero mismatches; no tests rerun. Local seal: 22,133 B / `9a0c62b2e382642dbe7a9bdcab51aa9fee3a07fbff78954c69ed062506e24161`, self excluded, status `PASS_TARGETED_E11_ONLY`, `seven_domains_complete=false`, `b1_acceptance=false`.

- Actual FULL-bootstrap SQL low: PASS15, ru_maxrss before 70,172,672 B; touched/unmapped above: PASS15, ru_maxrss before 2,350,645,248 B.
- Actual original namespace: PASS14, 19.2081 s, `PASS_NO_PG_EVIDENCE_NAMESPACE`.
- `BUDGET-BRANCH-CONTROLS.json`: 12 isolated production code-object cases + four detected mutants; synthetic resource metrics, production globals unchanged. Four RSS predicate lines checked; postwrite predicates are explicitly **static-only**, not four dynamically exercised branches.
- Sealed `SOURCE-DELTA-R18G.json`: 1127 B / `8505068f1efe81cde2a1d1bc5f935509fdb58e365ed058dbf3f9f443e53cf51e`; 750 exact rows, two exact inverse exceptions (suite two substitutions; design 1283-byte §10 append), unchanged regression. This is equality against r18f, distinct from the original frozen689 comparison in §4.

These results close the previously pending local E11 tests and must enter the successor qualification graph. Seal integrity and targeted PASS do not grant seven-domain, package or runtime acceptance. Pre-fix r18f negatives remain historical.

## 2. Existing executable building blocks

These are **derivation sources, not commands safe to rerun unchanged**. Several perform writes at import/module top level.

| Exact script / function | Reusable part | Required r18g correction |
| --- | --- | --- |
| `D/BUILD-R18D-QUAL.py:main` | Source identity, actual row delta/recheck, formal capture, new bounded R4 inputs/receipt, closure/rebind/reserve records | Replace old/new aggregate, exact changed-set and count assertions, outputs, previous source, external/Python pins; use current QF inputs. Its old 751 comments/output are stale. It does not itself adjudicate seven domains. |
| `D/CAPTURE-R18D.py` (top level) | `external_binding_from_cli` → `B1Inputs.capture(external_binding=..., full_python=...)` → `inputs.check()`; O_EXCL output | Derive new private `CAPTURE-R18G.py`: hardcoded old aggregate/752 assertion must bind final candidate. Preserve capture/check, do not replace with source-only hashing. |
| `F/QUALIFY-R18F.py` (top level; `checkpin`, `put`) | `_binding_observe`, exact bytes/metadata/xattrs, Python closure, prepared cache/tool verification, actual capture command | Device-only model cannot certify changed source. It requires a specific partial-attempt directory, asserts old source equality, retains old R4, and writes a seal. Do not execute it for r18g. Reuse verified QF declaration/closure only after current checks; regenerate source-dependent wrappers. |
| `QD/r4-rebind.py` | Original bounded named predicate, `function`, `inverse`, `checked` | Copy byte-exact into fresh qualification dir and supply new candidate-bound input JSON. Same bytes as `REV/r17h-source-refresh-01/qualification/r4-rebind.py`, SHA `c7e9368e162d63028062d070c511813ae5cf8f7f0f668402b820ed13b3ffd388`. |
| `P3/source-recheck-v3.py` | Manifest expansion equality, old691/frozen689 partition, insert-only proof, independent three-function bytes, isolated import-closure code | Old branch/750/design-only assertions are obsolete. Preserve original reference predicates; enumerate explicit historical and new exceptions instead of claiming 688 exact. |
| `REV/r17-wi3-rss4gib-01/qualification/SEAL-QUALIFICATION.py:main` | Seven-domain construction loop (lines 75–121), original ID order and receipt joins | Use as structural reference only. Old one-process-file delta, boundary counts and PASS claims are inapplicable; `execution_receipt` constructs an exit-0 record and must not substitute for actual new executions. Do not run this sealer. |
| `D/BUILD-R18D.py:main`, `relane` | Source-changing full-lane build, argv regeneration, spec/validator/owner/candidate/manifest/upstream order | Its old source counts, source-dependent receipts, copied PREPARE, inherited prefix PASS and control-delivery SHA need explicit new dispositions. It seals automatically. |
| `F/BUILD-R18F.py:rebound`, `refresh`, `device_guard` | Recursive new-path pins and device/source/external/Python/reserve join in PREPARE and root validator | `no_source_change`, old source aggregate, same-source device qualification and old campaign reason are false for r18g. Remap embedded device qualification to a new source-qualified wrapper, not only JSON paths. It seals automatically. |
| `REV/r17h-source-refresh-01/BUILD-R17H.py:main`, `base`, nested `relocate`/`pending` | Builds prefix/full1/full2; `base('prefix')` uses `REV/r17g-prefix-closure-rebind-01/lanes/prefix`; resets future authority; prefix worker uses `diagnostic_stop_after_prior=True` | Template for a fresh prefix, not the consumed r17h execution. Its literals/input pins and original snapshot must be replaced; do not invoke APPLY/SIGN/PREPARE/RUN helpers. |
| `F/LAUNCH-DETACHED.py` | Later detached owner launch with exact spec environment, DEVNULL stdin, O_EXCL logs, new session | Old lane/spec/validator hashes and FULL1_ONLY are hardcoded. Only a later new launcher may bind reviewed successor pins. No launch in this review. |

## 3. Concrete qualification inputs and command interfaces

Proposed fresh outputs, **not created here**: `REV/r18g-e11-rss4-source-refresh-01/qualification` (`QG`) and `prompt-exports/v25-r18g-e11-rss4-build-20261118-01` (`BG`). Names are recommendations, not an existing reservation or acceptance.

First finalize all applicable source changes, including resolution of section 4, then write fresh `CANDIDATE-SOURCE.json`, full `SOURCE-DELTA.json`, `SOURCE-RECHECK.json`, isolated `CANDIDATE-CLOSURE.json`, named inverse receipts and command/exits. Never predict counts or preserve `336d6fa7…` if another source changes.

Capture input JSON follows `QF/CAPTURE-INPUTS.json`: supply the exact `external_declaration` and `python_closure` records from QF, or freshly qualified successors if metadata changed. Existing closure is 112 file records, 21,916 B / `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03`; declaration is 4,670,303 B / `720400f7a7252f7f9e7f6e7889717bd0919405e81298bb4206a746ce5295a93c`. Do not confuse this with the local imported-module closure. Recheck all actual inputs; packing/restoration can change metadata even with equal content.

The following are future interfaces after deriving/reviewing scripts and absolute input paths; **not executed here**:

```sh
# PY=/Users/wxl/Projects/pg-agent/.venv/bin/python; cwd=ROOT.
# BG and QG must be absolute, fresh paths as defined above.
# Use the recorded capture env: HOME=ROOT, LANG=C, LC_ALL=C,
# PATH=/usr/bin:/bin, PYTHONDONTWRITEBYTECODE=1,
# PYTHONHASHSEED=0, TMPDIR=/tmp; no inherited provider/PG credentials.
"$PY" -I -B "$BG/CAPTURE-R18G.py" \
  "$QG/CAPTURE-INPUTS.json" "$QG/FORMAL-B1INPUTS-CAPTURE-R18G.json"
"$PY" -I -B "$QG/r4-rebind.py" \
  "$QG/R4-INPUTS-R18G.json" "$R4_INPUTS_SHA256"
```

Capture produces real source/Python/external records and `check_completed=true`. Publish a new qualification result with `external_validated`, `B1Inputs_check_completed`, actual source aggregate, argv/environment/exit and no acceptance. Existing `B1Inputs` implementation is `v25/harness/m1_b1_identity.py`; source enumeration is `b1_source_identity` at line 32.

Derive R4 JSON from `QD/R4-INPUTS-R18D.json`, not its receipt: replace `source`, aggregate/count, source recheck, qualification, E11 authority/delta and regression pin; retain checked historical references. Required flags are `bounded_R4_authorized=true`, `original_external_qualified=true`, and false finalization/runtime/root-final-candidate flags. Preserve `control_binding`, historical `root_amendment` and `V/references/ISOLATED-GLOBALS-BOOTSTRAP.txt` (602 B / `2fe9e59656257fd91d00cd324f20b483ea4e108cd3685c40982eac3647c276fe`); add the current amendment as a separate authority, not a replacement history claim.

R4 reads every new source row, checks capture/recheck pins, whole regression against `prompt-exports/v25-m1-b1-w1r-20261114-01/SOURCE-PINS.json`, and the independent `V/references/W2AB-run_prior.txt`, `W2AB-run_a4.txt`, `R4-A4-EXPECTED-INVERSE-v2.txt`. The inverse removes exactly the unique approved `copy_source=builder.a4_copy_source(before)` statement change; duplicates/normalized variants must reject. Required new receipt: `original_check_id=original_prior_A4_exact_function_bytes`, `check_count=1`, run_prior exact, run_a4 inverse exact, duplicate/normalized rejected. **Unchanged regression permits this bounded rebind; changed source invalidates reuse of the old source-bound receipt. No full R4/original8/68/9parts rerun is implied.**

Seven rows must use the exact order in `REV/r5-static-v3/QUALIFICATION-DOMAINS.json`. QD and QF rebind files contain no `domains` array and cannot alone satisfy this requirement.

| Original domain ID | r18g adjudication / concrete inputs |
| --- | --- |
| `source/frozen689/insert-only/three-functions` | New source + full delta; original691/DP0 references; exact E11 two-line inverse and §10 append inverse; historical exception ledger; canonical/lib 302/5 insert-only and all three byte slices. Section 4 blocks unconditional PASS. |
| `B1Inputs/external/Python` | New actual capture/check above; QF declaration/closure/cache/tool records as historical inputs; actual current equivalence/metadata proof. |
| `R4-original-named-predicate` | New original bounded predicate receipt above; no replacement detector. |
| `W1R/lifetime/glue` | Intersect actual W1R pins and local import closure with changed suite/design; retain exact unrelated input sets, requalify changed E11/lifetime dependencies with coordinator's new receipts. Aggregate-only reuse is insufficient. |
| `W2/W3` | Unchanged process/outer/cleanup guard bytes can retain behavior evidence after exact comparison. Attach new actual FULL-bootstrap E11 low/high evidence; do not equate lifetime RSS with sampled group RSS. |
| `W1 copy/equivalence` | Fresh candidate copy wrapper and affected source-control evidence. Existing controllers: `v25/tests/test_b1_a4_copy_adapter.py --evidence-dir <fresh> --python <PY>` and `test_b1_a4_source_controls_equivalence.py --evidence-dir <fresh> --python <PY>` under their required clean environment. The latter runs two live chains plus private assembly comparisons, not whole-live equivalence; check its output budget before scheduling. Root's current tests are not duplicated here. |
| `schema/supplemental` | Refresh source/resource/read pins; inspect actual inherited mappings in `REV/r17-wi3-rss4gib-01/full/full-reader-v4-4gib.py`, `DELIVERY-SCHEMA-v4-4gib-r17.json`, r5 supplemental reader and current acceptance-input list. Rerun only affected private reader/schema controls with actual receipts. If resolutions changes, its hardcoded reader pin changes too. |

## 4. Frozen inverses and projection: hard blocker

**A private qualification inverse is not automatically the runtime rebase predicate.** `v25/harness/m1_b1_resolutions.py:38` (`rebase_facts`) reads the historical `prompt-exports/v25-m1-b1-formal-integration-preparation-20261111-01/CURRENT-A4-SOURCE-691.json`. At lines 69–77 it accepts only the old design whole-file tuple (53,049 B / `d240ac2f…`) and exact 1792-byte append, then checks all other inherited files byte-for-byte. Current design is 54,332 B / `eda596d900767f4491b3dac48810f60307b74d19dc4dc3d1ee1643e59b3dcdfb`; E11 suite now differs from its frozen row. Consequently the current exact two-line + §10 candidate cannot satisfy this live predicate: `b1_rebase_rss3gib_design_inverse`, then suite `b1_rebase_inherited_source_drift` if design alone were addressed. Both generation (`build_resolutions`, line 222) and verification (`verify_resolution`, line 252) call it. No runtime rejection was executed here; this is a direct code/bytes contradiction.

A bounded read of the exact 689 historical rows found **685 exact + four differing paths**, not 688 exact:

| Historical-row difference | Current disposition |
| --- | --- |
| design | Old authorized §9 plus newly approved §10; require layered exact inverses to old 53,049 then 51,257 bytes. |
| `m1_a4_suite.py` | New approved two-line E11 exception; inverse must restore 87,594 B / `7c4a3959791c211907e32a30649ca0d2c1b7ea41ab436b7beca8f45514c4c2bc`. Same size does not imply same bytes. |
| `m1_reference_os.py` | Already QF source: 3289 B / `ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5`; old691: 3056 B / `a85deb9267fcca376289c2a0f0785f245f710c1b1cfbce8d642db7e49f04d7dc`. Historical r17d change, not introduced by this amendment. |
| `v25/vectors/v6/canonical/pg_numeric.json` | Already QF source: 111,715,893 B / `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3`; old691: 111,716,756 B / `b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792`. Historical r17h change, not a new E11 delta. |

The existing A4 Rust projection is `v25/harness/m1_b1_build.py:_B1A4CopySource.validate_workspace` and `B1Build.a4_copy_source`: validate current B1 identity, validate/pin the 29 Rust source rows, then inherited copy controls project 18 A4 Rust rows. It neither repairs nor exempts suite/design frozen hashes. New E11 bytes do not inherently invalidate this Rust-only projection; they do change the candidate identity and live E11 controls. `test_b1_a4_source_controls_equivalence.make_fixture` copies current candidate bytes and creates explicit private manifests; it is not a frozen689 inverse.

Existing historical exception evidence can be reused by exact inputs, but no reviewed production route here applies those exceptions to `rebase_facts`. Coordinator must resolve this named runtime/contract conflict before qualifying or releasing the successor. A narrowly checked forward inverse is a possible implementation proposal, **not performed or accepted by this report**; any resulting source delta requires final identity and affected controls to be regenerated. Do not modify old manifests, restore live source to pass a check, monkeypatch the old predicate, or silently label current frozen689 exact.

## 5. Prefix and lane dependency order

Fresh prefix is an existing requirement, not a new reviewer preference: `docs/plans/v25-m1-b1-3gib-closeout-execution-plan-2026-11-14.md:16` invalidates the subsequent chain after any candidate source change; r17 closeout plan §WI1c/§5 requires fresh-prefix independent/root acceptance before FULL1 and rejects FULL1 as a substitute. Two changed resource/source rows trigger it regardless of unchanged file size or frozen regression.

**Do not copy `D/BUILD-R18D.py` lines 202–206 unchanged:** it retains r17h prefix PASS and only substitutes `source_aggregate`. LF's current `PREDECESSOR-ACCEPTANCE.json` still pins r17h addendum/root acceptance. Those are historical; changing their wrapper aggregate cannot prove r18g prefix acceptance. Likewise r18f's partial FULL1 prior phases are not an independent fresh-prefix receipt.

For a future fresh lane, combine r18d source-rebuild logic, r18f current-device joins and r17h prefix rendering. Use source-qualified `r18g-e11-rss4` naming; proposed FULL1 name `r18g-e11-rss4-full1-release-01`. Set `campaign_retry_of=r18f-full1-release-01/run-01`, with actual masked A4 witness failure and diagnostic attribution limits. Never carry r18f's owner-loss/no-gate-failure reason.

Concrete pin order:

1. Final source/delta/inverses/closure → targeted receipts → actual B1Inputs → bounded R4 → seven-domain handoff + independent/root qualification.
2. Source-bound reserve/writer review: unchanged wall/file caps suggest no new writer topology, but ΔR=0 must be evidenced, not copied. Historical values: prefix 183,300,096 B; FULL1 2,478,190,592 B; FULL2 2,479,206,400 B. Fresh F−R admission remains necessary.
3. New PREPARE and spec; regenerate argv using `m1_b1_outer.full_entry_argv` (line 422) / `worker_entry_argv` (line 436) and current external binding. For prefix preserve `diagnostic_stop_after_prior=True`; FULL1 false. Keep exact 14-key outer environment and worker guardian key, private 0700 owner-home/XDG, original budgets except the explicitly amended E11 contract.
4. Render `ROOT-OWNED-VALIDATION.py` after final spec: new `EXPECTED_SOURCE`, exact spec pin, new source-qualified device wrapper and reviewed control handoff. Both PREPARE and validator currently embed QF qualification literals; reusing them would fail the source join. Both also retain old control-delivery assumptions; bind the new handoff consistently in candidate, upstream, release receipts and validators.
5. Re-pin `STATIC-READ-PINS`, `INDEPENDENT-ACCEPTANCE-INPUTS`, `ROOT-OWNER-LAUNCH`, `ROOT-CANDIDATE-RELEASE`, reserve, predecessor contract, carrier template, lane-release contract, package manifest, upstream, instantiate command, delta and later seal. Recursive path/size/hash validation must include embedded Python literals, not JSON records alone. Historical pins remain historical, not recursively rewritten to pretend old evidence used new source.
6. Independent package/root review → fresh prefix preparation/execution/independent/root acceptance → bind actual prefix acceptance into a fresh FULL1 package. No production outputs, launch intents, preflight directories or run-01 may be copied from a consumed lane. PREPARE and launch are one-shot later actions, outside this probe.

Exact later command interfaces, **only on the reviewed new lane after its blockers close**, with `L` an absolute successor lane path and the corresponding new hashes:

```sh
# umask 077, cwd=ROOT, approved recorded environment; PY as above.
"$PY" -I -B "$L/PREPARE.py" --root-inputs-sha256 "$NEW_UPSTREAM_SHA256"
"$PY" -I -B "$L/ROOT-OWNED-VALIDATION.py" \
  --root-release-sha256 "$NEW_ROOT_RELEASE_SHA256" PREFIX_ONLY
```

The second interface belongs inside a newly pinned detached launcher derived from `F/LAUNCH-DETACHED.py`, with prefix-specific spec/validator pins and mode; do not run it in a transient foreground tool session. For later FULL1 its terminal mode is `FULL1_ONLY`. `REV/r17h-source-refresh-01/PREPARE-ENTRY-R17H.py` is an additional historical wrapper, not permission to replay its consumed prefix. No preparation/launch command above was executed.

## 6. Readiness disposition

Hard blockers to release: unresolved runtime frozen inverse above; no new seven-domain/source-qualified capture/R4 handoff yet inspected; no fresh prefix for the changed candidate; no reviewed successor spec/owner/validator/control/device/reserve joins; reported free space below historical admission thresholds. The targeted E11 evidence is now complete and its local seal integrity verified; it is no longer the pending-test blocker.

Not requirements established by this review: a broad full-finite rerun (remaining 0 stays 0), rerunning the full R4 suite, automatic full25 rerun absent an affected input, another RSS diagnostic, disk-wide scanning, mandatory packing of any directory, or inventing another approval gate for the already approved E11 amendment. Packing is conditional on a separate transitive-read/active-owner eligibility check; consumed r18f evidence, validation-preparation references, archive generations and prepared tools remain retained. This review neither certifies archival eligibility nor measures free space.

## 7. Authority/inverse addendum — r17d reference OS and r17h numeric only

Added 2026-11-19. Read-only evidence review; no production/helper execution, tests, source changes, freeze or packing. Aliases: `RD=REV/r17d-release-01`, `NC=REV/r17d-wi3-native-pgembed-01`, `NF=REV/r17h-numeric-freeze-01`. This addendum refines §4: both historical changes have signed acceptance beyond mere source membership, but **that acceptance does not itself implement or explicitly amend the frozen689 runtime predicate**.

### 7.1 Verified authority and immutable evidence anchors

Rehashed the following exact artifacts and checked 12 selected signed-receipt→review/source/result/index/comparison pin joins: no mismatches. These are the useful small records; there is no need to replay the freeze or the r17d control runner.

| Artifact | Bytes / SHA256 | What it establishes |
| --- | --- | --- |
| `prompt-exports/v25-m1-b1-formal-integration-preparation-20261111-01/CURRENT-A4-SOURCE-691.json` | 432640 / `35a3df838ccb5f68b854aa2bcdecd75c19c020d93383e5a5f96730d909b3a398` | Immutable original rows, including reference OS `3056/a85deb92…` and numeric G1 `111716756/b174de1d…`. |
| `RD/R17-DURABLE-ADDENDUM-ACCEPTANCE.json` | 17432 / `69c2f60fb108fc431ff804999e015da8a28de2b101b265cb9169d8475f6f7e33` | `accepted/root_acceptance/independent_acceptance=true`; accepts closure v2 and r17d static forward package; explicitly lists the two extra source changes, outer + reference OS. |
| `RD/ROOT-RELEASE-ACCEPTANCE.json` | 40442 / `b9ba289e9e32691e7d36975a27601503d1ccb7a9fa1d6000bf5831e731a99e8a` | Root static release-delta acceptance, signed 2026-11-16T13:22:32Z; pins prior addendum and source manifest at aggregate `23eab867…`; not production/B1 acceptance. |
| `RD/qualification/SOURCE-DELTA.json` | 250900 / `cd2caafdefe4010ce5b176b3bb00e15375c41cd613038618842d80113de9775e` | `rows` carries exact old/new source records; `r17d_delta_from_r17` binds C5. This is transition evidence, not an executable inverse. |
| `NF/ROOT-R17H-NUMERIC-FREEZE-RECONCILIATION-ACCEPTANCE.json` | 3745 / `dc3d4211d528bb81ccfae0cc0ecb90ebeed2fb201023c0127429fa788448f663` | `root_signed=true`, `status=ACCEPTED`; `effect.executed_direct_freeze_accepted_for_b1_source_identity=true`; `freeze` explicitly pins G1/G2, old/new aggregate and changed paths. |
| `NF/G1-G2-COMPARISON.json` | 3146 / `c968a0ebe8514dc1a08571ee167b18f5a97ff23bdfbe2445896c82b4e18efe43` | Exact old/new row tuples, semantic equality, separately enumerated metadata and 35-input provenance changes. |
| `NF/FREEZE-RESULT.json` | 2787 / `e2b3b87891407db75198e0e8030733e43dcb7b73a99f6e0dcf3e4f0b06602436` | Actual direct FREEZE-01 outcome; pins comparison and evidence index. |
| `NF/FREEZE-EVIDENCE-INDEX.json` | 3709 / `8c1da28db39aff0139afef45d3865de327c7dedabccb53bbfb6da5fc01144c72` | Exact retained artifact bindings. Package-relative entries except live vector, which is repository-relative. |

The r17d addendum pins `docs/reviews/v25-m1-b1-r17d-durable-addendum-independent-review-2026-11-16.md` (20981 / `f227287722fd633b14c337a7fa0abfbe8989f0eaa21616559c68db646726a8e3`); root release pins `…r17d-release-delta-independent-review-2026-11-16.md` (21777 / `7814202433f84a4988921a63a5feac5b0bcac5a139113da2058758f5a6de4da6`). The normative decision trail is `docs/reviews/v25-m1-b1-r17d-pgembed-ruling-2026-11-16.md` §§1/4/5: retain strict `validate_python` comparison, change fixture provenance to the four actual native binaries, reject old incompatible receipts.

The numeric root receipt's `accepted` map pins the executed-freeze reconciliation review (26756 / `bf6f1d23651bd93b8094ee5f85d87dbff6b56786327527972b71adce79c1eb7c`), reconciliation appendix (13133 / `658296fa6e54b501f472d9771181e072471b42029a63ffddf1503f4a08001fd4`) and its independent review (23304 / `27e1d123899fb4efe7c49e9d10bf7ab3b3355b030a344b9e9724f8f4aa980ba4`), all under `docs/reviews/v25-m1-b1-r17h-…-2026-11-17.md` with their exact paths in that map. This closes the direct-run governance deviation. **Do not use `r17h-numeric-freeze-rebind-02` as executed evidence:** its accepted wrapper never ran; no wrapper allocation/result is needed or to be fabricated.

### 7.2 Reference OS: exact reproducible inverse exists

Retained old bytes: `prompt-exports/v25-m1-b1-w1-implementation-20261113-01/source-controls/fixtures/A4/v25/harness/m1_reference_os.py`, independently verified **3056 B / `a85deb9267fcca376289c2a0f0785f245f710c1b1cfbce8d642db7e49f04d7dc`**, exactly the original691 row. Current bytes remain **3289 B / `ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5`**.

A read-only in-memory inverse of the current file used these three literal hunks, each occurring exactly once, and yielded byte-for-byte the retained old file, including its complete size/SHA (not AST/normalized equality):

1. Remove the four-line module block `PG_BIN=Path('/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin')\nPG_TOOLS=('initdb','pg_ctl','postgres','pg_config')\n\n\n`.
2. Replace the complete indented line `paths=[shutil.which('uv'),sys.executable,'/bin/sh','/bin/bash',*[PG_BIN/name for name in PG_TOOLS]]` with two lines: `pg=Path('/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin')`, then `paths=[shutil.which('uv'),sys.executable,'/bin/sh','/bin/bash',*[pg/name for name in ('initdb','pg_ctl','postgres','pg_config')]]`, both with the original four-space indentation.
3. Replace the three new provenance-comment lines beginning `# The fixture's provenance is the native PostgreSQL build it executes. The` plus `sources=images_identity([PG_BIN/name for name in PG_TOOLS])` with the original indented `sources=images_identity(Path('/Users/wxl/Projects/pgembed/src/pgembed').glob('*.py'))`. The current/retained-old file pins above disambiguate every byte of the comment block.

Useful historical helper: `NC/RUN-R17D-CONTROLS.py` (12495 / `89e941c627dce35acc2b09fd9d20393156f59dce7899e8cfd506d1958e228071`), specifically `c2_native_equality()` and `c6_reference_compatibility()` (line 202). **Read its records, do not import/run it as a runtime inverse.** C2 receipt is 1791 / `288f81e6cb45beb4e74ca1757618f4f84937d20295e71a8ca3b9ef2f3e448cb1`; C6 is 921 / `87d4ee2c3c60ce0285b1e659abe223c285ad4a4efa71c8445e06d4867042aeaa`. C2 binds the prior A4 `pg-tools-before.json` and four unchanged native binaries; C6 explicitly says new native projection validates while old editable-Python projection fails closed. Neither claims the old Python provenance is semantically identical or grants a generic frozen-file exception.

### 7.3 Numeric: exact archived endpoints and bounded transition evidence

Verified by streaming raw hashes, without running a generator, comparator or PG:

- `NF/G1-archive/pg_numeric.json` = **111716756 B / `b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792`**, exactly original691.
- `NF/evidence-01/pg-numeric.json` and live `v25/vectors/v6/canonical/pg_numeric.json` both = **111715893 B / `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3`**.

There is **no simple text inverse supplied by the inspected r17h records**: run-specific metadata changed in `build_identity`, `pg_profile_sha256`, `reference_capabilities`, `source_before/source_after`. The useful bounded proof is `G1-G2-COMPARISON.json` plus its signed result/reviews: exact 24,672 cases (both canonical case hashes `04d3aa935fef95be8a3b0e1e3be71293ab9706df19d990e3956358a012ec3da6`), exact three seed profiles, Python/encoding, and response transcript hash `664af09f1619eb0dbd60d684787f1c71c07ec93c969e5187426cafa21dd2c3a1`. The independent reconciliation review checked every case/response binding; that semantic execution is historical evidence, not rerun here. It separately identifies the sole 35-input source change as reference OS and the sole 750-source-row change as the numeric vector.

For exact old-byte comparison the retained G1 file is a reproducible endpoint; it need not and must not replace the live G2 vector. A proposed runtime projection should require the exact original row AND exact approved G2 tuple, then compare a separately bound G1 endpoint or produce an explicitly labelled old-identity projection. It must not normalize arbitrary numeric documents or accept future vectors merely because case counts match.

### 7.4 Safe consumption and remaining authority distinction

**Known permission:** root accepted the specifically enumerated r17d source delta and the exact r17h direct freeze for B1 source identity. **Not found in these inspected receipts:** an explicit amendment of `rebase_facts`, permission to skip either old691 check, or a declaration that all frozen689 current bytes remain equal. `RD/qualification/SOURCE-RECHECK.json` contains `frozen_actual_exact: true`; its current-source checks and inherited flag are not an inverse proof. The root's new qualified projection must state its reliance on these accepted deltas explicitly; this review does not silently reinterpret static acceptance as a general validator relaxation or request fresh approval of the already accepted historical changes.

Concrete implementation boundary for the coordinator:

- Add only exact-path exceptions for these two historical transitions. First require each manifest row's old size/hash and each live file's approved current size/hash. Reference OS can then run the exact three-hunk inverse above and the existing final old-row check. Numeric can use the pinned G1 endpoint plus signed transition metadata; retain live G2 identity separately in candidate/resolution facts. Do not report literal current-byte equality after a projection.
- Keep every unrelated inherited row on the original size/SHA check, retain the 689 exact-set/duplicate constraints and canonical/lib insert-only checks, and leave regression functions untouched. Suite/design projections are the coordinator's separate current task. No broad `path in allowlist → continue`, suffix matching, permissive AST comparison or caller-provided replacement hash.
- `v25/harness/m1_b1_resources.py:bound_json` (line 22) requires exactly one matching pin in `builder.input_snapshot.external['files']` or `builder.source['files']`, then checks actual size/SHA. In the retained QF formal capture, **original691 is bound; the W1 old reference copy, both r17d root receipts, numeric G1 archive, numeric root receipt and comparison are not**. They cannot simply become untracked runtime reads under the old B1Inputs capture.
- Therefore either qualify an exact compact resolution-metadata document in the new source/readset (carrying verified historical authority pins and exact old/current tuples; no need to load 111 MB G1 at every check), or explicitly add/pin the selected private evidence through the existing input-capture/catalog path before runtime consumption. Actual raw-G1 consumption would add its storage/readset dependency. Recompute B1Inputs/closure, affected resolution/reader pins and bounded qualification for whichever route is implemented. This is a design recommendation, not a source change made here.

No existing inspected r17d/r17h helper is a ready-made safe production frozen689 projector. The records above are sufficient exact transition inputs for a narrowly named, newly qualified implementation; the present runtime predicate still needs that implementation.

## 8. Strict runtime projection — design review and smaller embedded alternative

Added 2026-11-19. **Design disposition: the embedded-constants alternative is suitable and preferred for this fixed four-path change**, subject to the requirements below. A separate compact JSON is optional, not a requirement established by §7. This is a design review, not acceptance of the implementation currently being edited by the coordinator. No source edits, tests, gate/PG/provider calls, archive operations, preparation or launch were performed in this review.

### 8.1 Contract placement and authority boundary

`v25/gate/source_manifest_b1.json` already includes `v25/**/*.py` and `v25/gate/*.json`. Exact tuples, literal inverse hunks and historical authority pins embedded in `v25/harness/m1_b1_resolutions.py` therefore receive the same candidate source binding without another file/input. Keep them fixed and versioned, with no environment, caller, receipt or path-discovery override. The final qualification must bind the actual module hash and candidate aggregate; do not embed that aggregate or the module's own hash in the module and create a hash cycle. Runtime can retain only its existing bound original691/baseline inputs and current candidate-source reads.

At qualification time, verify the §7 immutable receipt→review/delta/comparison joins and record their exact pins with the new module/source identity. Embedded authority pins are provenance declarations, **not evidence that runtime reopened or revalidated those historical artifacts**. Runtime facts must distinguish `authority_validation_stage=qualification` from the tuple/inverse checks actually performed there. Retained historical acceptance authorizes the enumerated source transitions; it did not already amend `rebase_facts`. The successor qualification must explicitly describe and accept this newly implemented projection on that basis, without claiming retroactive permission for arbitrary frozen exceptions.

If a separate JSON is chosen instead, require a fixed size/SHA in the source-bound module, a closed versioned schema, strict types and duplicate-key rejection; hash and parse the same raw buffer. It must not become a caller-selected policy. Neither placement needs a runtime import of private helpers, a G1 archive read, or a new mutable authority input. Any such extra read would instead require an explicit B1Inputs binding.

### 8.2 Minimum predicate and factual output

- Pin original691 to the §7.1 immutable bytes; enforce 691 unique canonical paths and the exact original membership, including exactly two Rust insertion rows and 689 inherited rows. Reject duplicates/missing/extra rows even if counts balance. The four fixed exception paths must each appear exactly once; the remaining **685** must match current raw size/SHA exactly. Validate candidate records against the bytes used, not merely an aggregate string supplied by a caller.
- For each exception, first require the original row's exact old tuple and the live bytes' exact approved current tuple. Design must undo both exact append layers; suite must undo exactly the two approved substitutions; reference OS must undo the three literal §7.2 hunks. Enforce occurrence counts and order as applicable, then hash the actual reconstructed bytes against the old row. No whitespace normalization, generic replacement or skip-on-allowlist branch.
- Numeric must explicitly use **old-identity projection**, with both exact G1/G2 endpoints and historical transition pins retained. Record the actual live G2 tuple separately. Do not invent reconstructed G1 bytes, assert byte equivalence, or use case-count/semantic equality as permission for any other live vector. This does not replace live A4 numeric execution/validation.
- Preserve canonical/lib baseline bindings and equal/insert-only comparison; replacement/deletion of original lines must still reject. Keep regression functions frozen. Read/hash/transform a consistent buffer for each checked file; the projection must not rewrite live or historical files.

`no_old_validator_widening=True` is ambiguous and cannot accurately describe the complete new runtime acceptance predicate: it now accepts four explicitly projected current paths rather than the prior single documentation inverse. **Preferred:** introduce a versioned facts shape, replace that unqualified Boolean with precise claims such as `unlisted_inherited_rows_exact=true`, `exact_current_inherited_count=685`, `projection_count=4`, and per-path `{method, old, live, projected_identity}` facts. Mark byte reconstruction only for the three actual inverses. Report historical-validator artifact preservation separately, and only to the extent byte pins establish it. If retaining the old field, set it to `False` with an explicit meaning of “runtime accepted-input predicate unchanged”; do not redefine `True` silently.

`old_689_sha256` may retain its original value and meaning as the digest of the ordered original inherited records. It is **not** a digest proving that 689 live files remain byte-exact. Preserve that ordering, label the baseline meaning, retain `candidate_source`, and bind projection policy/version plus qualified authority pins in the new facts. A module binding through candidate source is sufficient for the embedded alternative; an additional self-hash is unnecessary.

### 8.3 Existing consumers and minimum bounded checks

The inspected production field references are confined to `m1_b1_resolutions.py`. Its producer writes `rebase_facts(builder)` and `verify_resolution(REBASE, ...)` reconstructs it and calls `typed_equal`. `m1_b1_contracts.py:45` checks exact Python types, complete dict key sets, list lengths/order and scalar values. Thus both sides can adopt the new facts shape together; old receipts must fail rather than enter a dual-schema/subset compatibility path. `test_b1_proof_controls.py` calls the function; execution-plan/overlay references use the proof ID, not the old four-field layout. This finding is scoped to the inspected production/test and retained private reader paths, not every historical artifact.

There **is** a concrete historical schema/value consumer: `C/source-qualification/f07-sourcequal-v3/f07-rebase-controls.py:91` requires canonical equality with legacy facts, checks `old_689_sha256`, assumes 688 unchanged rows, and emits `old_rebase_facts_shape_and_values_preserved_except_candidate_wrapper=True`. Its `VERIFIER-correct.json`, `VERIFIER-forged_old689_digest.json` and `F07-REBASE-CONTROLS-RECEIPT.json` retain the old facts. These remain historical evidence; they cannot be relabelled as controls of the new four-path policy. The retained `REV/r17-wi3-rss4gib-01/full/full-reader-v4-4gib.py` also pins the old resolutions module (`57ac65e9fe12f6a8d883308fe8190aad44ceae1c16be194dbff842fd9e5162d0`), requiring a qualified forward pin even absent field-level dependence.

Minimum new bounded controls, to be executed by the coordinator against the actual production function and verifier: positive exact candidate; each old/live tuple mismatch; design layer/suite substitution/reference hunk mutations and failed reconstructed-old hash; numeric live drift and honest identity-only facts; one unrelated inherited mutation; duplicate/missing/substituted membership; canonical/lib replacement/deletion; forged facts (extra/missing keys, wrong types, projection/live identity, original digest, policy/authority pin). Include focused synchronized-outer-pin mutants where needed to reach inner inverse checks. Verify the immutable original manifest and frozen regression remain unchanged. For JSON placement only, additionally test contract drift, malformed schema and duplicate keys. No PG, large-memory E11 repetition or full-finite run is required to establish these bounded projection properties.

Remaining release condition: qualify the final changed source and facts schema, refresh affected reader/resolution bindings and receipts, then follow the already documented fresh-prefix route. No new generic approval gate is introduced by this addendum; implementation correctness and actual control results remain unreviewed here.

### 8.4 Current implementation inspection — fix before qualification

Read-only follow-up at the coordinator's request. Inspected the current module and new controls; did not execute them. Snapshot pins sampled during this inspection: `v25/harness/m1_b1_resolutions.py` **24934 B / `7b826f4f55a0fb06afe4137bf3b379fd53f624d6baf9d6e8200fe3d81330709e`**; `v25/tests/test_b1_rebase_projection.py` **5740 B / `2aca10c378880fdd0e5eaf9cc9acac53b529f9c84319dac704804fc0fb74c7a2`**. These identify the inspected candidate, not a sealed/final qualified source.

**Required implementation fix — bind the parsed original manifest to the fixed-pin buffer.** In `rebase_facts`, `before = bound_json(relative, builder)` is parsed from one read; `original_raw = ...read_bytes()` is a later read checked against the fixed `432640/35a3df83…` tuple. The code then uses the earlier `before`, not `strict_json(original_raw)`. Consequently the new fixed pin does not directly authenticate the parsed object being traversed if reads differ. Minimal local repair: retain the existing bound-input check, verify `original_raw`, then parse/use that very buffer. Optionally require `typed_equal(before, strict_json(original_raw))` to reject a differing earlier observation. There is no need to change the generic `bound_json` API. Add a bounded differing-read control showing a substituted parsed object cannot determine the accepted inherited set. The 691 unique-path/count/subset checks are otherwise appropriate: once the consumed object comes from the fixed immutable bytes, that pin fixes full membership, so a second hardcoded list of 691 paths is unnecessary.

**Required qualification coverage — extend the current controls beyond the projector helper.** The new script exercises real positive `rebase_facts`, exact endpoint failures for all four paths, unrelated-file rejection, `_inverse_once` occurrence failures, JSON roundtrip comparison and one forged count. It does not yet exercise malformed/duplicate/missing/substituted original membership through `rebase_facts`, immutable-manifest pin failure, canonical/lib replacement/deletion, synchronized-outer-pin mutants reaching the actual design/suite/reference inverse branches, or the `verify_resolution(REBASE, ...)` entry. Add bounded isolated controls for these properties; keep genuine pin-failure cases distinct from inner-guard controls that deliberately substitute a loader/pin in the test harness. Exercise the real verifier with a correctly pinned synthetic receipt and with extra/missing fields, Boolean-versus-integer, forged numeric live/reconstruction facts and authority metadata. A direct `typed_equal` call alone does not cover receipt parsing/binding. This is a missing-evidence finding, not a claim the pending test command failed.

Other inspected behavior matches the design:

- `_REBASE_TRANSITIONS` contains exactly the four §7 endpoints. `inherited_source_projection` checks original and live tuples before dispatch; the three inverses finish with old size/SHA verification. Design's exact whole-live pin plus the previous-prefix and §9 suffix pins also fixes the removed §10 suffix; a separate §10 suffix hash is not necessary for correctness. Suite/reference replacements each enforce one occurrence. No broad path exemption was found.
- Numeric returns `None` for reconstructed bytes, records `kind=accepted_old_identity_projection`, exact original/live tuples, `literal_current_bytes_equal=False` and `old_bytes_reconstructed=False`. This is truthful identity projection. The fact names do not claim runtime semantic comparison or archived G1 reconstruction. `historical_authority_checked_at_runtime=False` correctly limits the authority assertion; the final qualification still must verify the listed joins.
- The returned facts contain JSON-compatible dict/list/scalar values. In particular, authority tuples are converted to lists of dictionaries, avoiding the tuple→JSON-list mismatch with `typed_equal`. `no_old_validator_widening=False` and the policy/count fields resolve the earlier misleading equality claim. `old_689_sha256` remains an ordered-original-record digest. Static inspection finds no JSON roundtrip type defect; an executed PASS is not asserted here.
- Canonical/lib equal/insert-only logic is retained. Its local baseline check remains presence-only in the external map, as before; end-to-end baseline integrity still depends on the existing bound B1Inputs validation lifecycle. The new script explicitly reports `fresh_B1Inputs_check=False`, so its result cannot substitute for that lifecycle or qualification.
- `build_resolutions` and `verify_resolution` both call the same updated `rebase_facts`; the verifier retains strict whole-object `typed_equal`. `test_b1_proof_controls.py:115` calls the function without an old facts-shape assertion. No production schema-compatibility shim is needed or recommended. The historical F07 dependency described in §8.3 remains incompatible by design. Directly rechecked `full-reader-v4-4gib.py:57`: its source pin map still names resolutions `57ac65e9…` and suite `7c4a3959…`; the qualified successor reader must update both final pins and any enclosing reader/package pins. This is an expected forward-qualification dependency, not a reason to edit old receipts.

Disposition: the embedded implementation has the intended bounded endpoints and honest facts; fix the manifest-buffer join and complete the listed bounded evidence before qualification. Review of the coordinator's final revised bytes/control results remains pending. Only this report was edited by the reviewer.

