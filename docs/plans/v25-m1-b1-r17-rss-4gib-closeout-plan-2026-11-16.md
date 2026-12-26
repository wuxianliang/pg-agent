# B1 r17 4 GiB static revision and forward-package plan — 2026-11-16

**Oracle reconciliation**: group `4DB4D0F9-6227-470E-A052-0FC3D3F122F2`, 2/2 lanes completed (`new-chat-A2D915` = L1, `new-chat-oracle-2-3A5CC6` = L2); both were read through `End of Oracle group: 2 lanes above.` This plan implements Work Item 1 only. “Accepted” below means adopted as an implementation rule, not that r17, production, or B1 has been accepted.

| ID | Lanes | Material claim and checked evidence | Disposition |
|---|---|---|---|
| O01 | L1+L2 | Change only the shared RSS constant, preserve owned/inner domains, comparisons, reasons, and all other budgets. Confirmed at `v25/harness/m1_b1_process.py:18,21` and `m1_b1_outer.py:633,752`; coordinator decision 1 is explicit. | accepted |
| O02 | L1+L2 | Recompute source750/closure46 and all downstream identities. Baseline `CANDIDATE-SOURCE.json` is 750 rows, aggregate `755b8a94…`; fresh enumeration before editing was byte-identical. | accepted |
| O03 | L1+L2 | Rebuild exactly seven qualification domains and run bounded R4 with `check_count=1`, not original8/68/9parts or full finite. Evidence: accepted `QUALIFICATION-DOMAINS.json` and `f07-sourcequal-v3/r4-rebind.py`. | accepted |
| O04 | L1 | Conditionally omit fresh278 and let FULL1 satisfy it. The FFD contract pins old source `755b8a94…` and old prefix root acceptance; the 3 GiB plan invalidates the chain after source changes; coordinator decision 6 requires fresh prefix by default. | rejected |
| O05 | L2 | A new fresh278 prefix is distinct from FULL1 (exit 2 versus 0, 278 versus 284 command records, no A4/PG/formal/consume, `RETURNED_UNUSED`). Confirmed by FFD §3 and the 3 GiB plan §2. | accepted |
| O06 | L1 | “278 commands” means the sealed prefix within the full sequence, while FULL retains all original obligations. The governing plan fixes 278 seals plus six late joins = 284 records and all other full gates; user says all 278 sealed commands and all other gates unchanged. | accepted |
| O07 | L2 | FULL must retain 284 records, 6634 requests, 607 obligations, 6679 assertions, 6692 physical receipts, all business/PG/cleanup predicates. Confirmed in the governing plans and FFD; no production run is in this work item. | accepted |
| O08 | L1+L2 | The 23 writer calls must be inventoried with no default-zero and no duplicate charge. `r11/BLOCKER-FACTS.json` contains exactly 23 `writer_calls`; topology and C01–C18 reserves were checked. | accepted |
| O09 | L1+L2 | Existing claim/dispatch/source/snapshot charges use C01–C18 and need no new measurement if their fixed domains still hold. Confirmed by root forward-capacity acceptance and final r16 writer/guard modules. | accepted |
| O10 | L1+L2 | Any unbounded writer, topology change, cross-device/xattr/clone/sparse case, or required new measurement is BLOCKED, not an improvised charge. This is also the coordinator stop rule. | accepted |
| O11 | L1+L2 | If all writers fit, preserve full1 R=2478190592 and full2 R=2479206400 and prove ΔR=0; otherwise calculate a new forward R. No new measurement is launched automatically. | accepted |
| O12 | L1+L2 | Fold all four r16 runtime patches into r17 static bytes. Current r16 full1 pins confirm changed instantiate/release/PREPARE/root-validator bytes and unchanged full2 static bytes; no failed run-01 file is a lane template source. | accepted |
| O13 | L1+L2 | Build clean prefix/full1/full2 lanes and re-pin every downstream file; execute `instantiate()` only in private controls, never submit a label. Evidence: r16 `RUN-R16.py`, static index, and coordinator decision 5. | accepted |
| O14 | L1 | Reuse the r16 Python closure only if its 15 pgembed pyc and four source inputs remain exact; otherwise regenerate. A fresh byte check is required and any pgembed restoration needs private hashed backup/restore. | accepted |
| O15 | L2 | Never reuse `PYTHON-CLOSURE-R16.json`; generate a current closure. Reconciled with O14 by generating a new r17 closure receipt from current bytes and comparing it to r16, never copying the old receipt as the new identity. | accepted |
| O16 | L1 | Preserve q05 process-only qualification if its accepted references do not pin `m1_b1_process.py`. Searches of the q05 root acceptance and independent live evidence found no such reference or 3 GiB literal. | accepted |
| O17 | L2 | Do not temporarily modify pgembed user files; use a private authenticated closure. Coordinator permits restoration only with private hashed backup and after-restore evidence. This implementation first attempts a no-modification path and stops if that is impossible without required capacity/production work. | accepted |
| O18 | L1+L2 | Root/independent source, capacity, and package acceptance remain separate responsibilities; implementer cannot self-accept. All such receipts remain pending in this handoff. | accepted |
| O19 | L1 | Analyze old heartbeats before a future launch and pause only if existing data proves 4 GiB must fail. No launch is authorized here; this belongs to the later root launch checklist, not WI1 completion. | accepted |
| O20 | L1+L2 | Preserve r11–r16 and all historical bytes, do not clean up failed evidence to make space, and do not run Git/main/B2. Current free-space check needs no cleanup. | accepted |
| O21 | L2 | The prefix needs its own R rather than blindly inheriting FULL R. The fresh prefix reuses the accepted original prefix topology and R=183300096 only after a subset/domain check; the WI3 FULL writer overlay is not imposed on that older prefix topology. | accepted |
| O22 | L1 | FULL2 remains the original unused opportunity and B1 release requires FULL1 then FULL2 acceptance. No FULL2 prepare/launch or B1 release belongs to WI1. | accepted |

No material lane disagreement remains unresolved after the coordinator's explicit fresh-prefix decision and the fresh-closure reconciliation above. L1's optional prefix omission is rejected, not silently omitted. L2's stricter no-pgembed-restoration preference is adopted where possible without turning it into a new production requirement.

## 1. Scope and invariants

Work Item 1 delivers an r17 static revision and a review/launch-preparation package at:

`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/`

The `3gib` ancestor name is historical. r17 is a forward overlay of r16; r11–r16 and failed r16 `run-01` remain read-only. No prefix/FULL1/FULL2, carrier, launchd job, production PG, provider, Git write, branch switch, main, or B2 action is permitted.

The only production source delta is `v25/harness/m1_b1_process.py:18`: `3 * GIB` → `4 * GIB`. The 4 GiB authority is `docs/reviews/v25-m1-b1-rss-4gib-amendment-2026-11-16.md`. The design and F07 inverse code remain unchanged. Historical failures and acceptances keep their original meanings.

Expected source identity is exactly 750 files and closure46, with 749 equal rows and only `m1_b1_process.py` changed. Any other result stops the work. The new source aggregate and all pins are computed from actual bytes, never guessed.

## 2. WI1a — source, seven-domain rebind, R4, and boundary controls

1. Emit `SOURCE-DELTA.json` with every old/new row, path, size, SHA256, equality status, aggregate, closure count, and the unchanged design1792 exception. Preserve old source and closure pins as historical inputs.
2. Fresh-enumerate the source manifest and isolated import closure. Generate a new r17 Python-closure receipt and compare current pgembed source/pyc inputs to r16. Do not alter pgembed if the r16 pyc closure remains usable. If temporary source restoration is genuinely necessary, first back up every touched source/pyc into the private r17 root with before hashes, restore afterward, and record after hashes; never rely on `/tmp` alone.
3. Produce exactly seven `QUALIFICATION-REBIND-R17.json` rows in the original order. Reuse behavior only where input bytes are exact; rebind candidate wrappers; rerun the changed RSS/reader/schema controls. Do not rerun full finite or original8/68/9parts.
4. Reissue the original bounded R4 predicate using the accepted script and reference bytes. It must prove `run_prior` exact, the unique `run_a4` statement inverse, duplicate/normalized rejection, and `check_count=1` against the new aggregate.
5. Exercise real production code objects with isolated collaborators and no 4 GiB allocation:
   - Guardian: 4294967295 and 4294967296 accept; 4294967297 rejects `b1_guardian_rss_resource`.
   - inner owner: 4294967295 and 4294967296 accept; 4294967297 rejects `b1_resource_group_rss`.
   - both domains accept regression value 3291889664.
   - old 3221225472 spec, mixed owned/inner thresholds, `<` for `<=`, and `>=` for `>` are rejected by targeted controls with named reasons.
   - capability and `LIMITS` both equal 4294967296; non-RSS limits and source-identity checks remain unchanged.
6. Create `full-reader-v4-4gib.py` from the latest accepted v8-c07 reader, not an older v3 reader; retain all F01–F08 fixes and update only the new process pin/version plus its resource-profile mapping. Create a corresponding schema/profile and run the 25 synthetic FULL controls: positives exit 3, targeted negatives exit 2, driver exit 0. These are not production acceptance.
7. Deliver source/qualification handoff with `production_authorized=false`. Independent delta review and root source acceptance remain checklist items, not implementer-issued receipts.

## 3. WI1b — 23-writer forward capacity

Scan and pin the final writer bytes, reconcile the exact 23 `writer_calls` in r11 `BLOCKER-FACTS.json`, and emit `WRITE-SITE-INVENTORY.json`. Each row records source/call/output grammar, phase, lifecycle, serializer/cap, charge class, and the C01–C18 or raw-B/A/D basis. The four phase `.claim` call sites share one lifecycle charge: two coexisting 48 B files per lane, logical 96 B and allocated/free reserve 16384 B, not four separate new charges.

The postterminal `AUDIT-DISPATCH.json` schema is closed to lane/attempt and the three pin fields. Validate the real maximum serializer projection below 131072 B, retain its one-file logical charge 131072 B and allocated/free reserve 262144 B, and refuse over-cap before O_EXCL. NORMAL membership remains only a pin copy and is not charged again.

Native source append/truncate/identity replacement/out-of-bounds reads remain named failures under `G_source=0`; source growth is not converted to lane R. The single snapshot copy retains its existing 134217728 B row and is not charged again. Pre-F physical objects and existing raw-B/A/D objects are not duplicated. POSTRUN caps remain 809/3293 B and other writer rows retain their positive charges.

Compute for each FULL lane:

`B_fwd = raw_B + 96 + 131072`; `A_fwd = raw_A + 16384 + 262144`; `D_fwd = raw_D + 16384 + 262144`; `C_fwd = max(B_fwd,A_fwd,D_fwd)`; `R = C_fwd + 168787968`.

If and only if every row fits the existing domain, `FORWARD-CAPACITY-R17.json` proves ΔR=0: full1 R=2478190592 and full2 R=2479206400. A new r17 forward-capacity acceptance package is still required for independent/root signature; the old acceptance remains historical. Any unbounded/new-topology writer stops with a named BLOCKED and no measurement is started.

The fresh prefix uses the accepted original prefix static topology and existing R=183300096 only after proving it is not the later WI3 FULL writer topology and that no new prefix writer is introduced. FULL R is not copied into the prefix.

## 4. WI1c — clean r17 package and preflight rehearsals

1. Start from r16 static-index pins, not `lanes/full1/run-01`. Reuse validated r16 static bytes where appropriate and render new r17 paths/pins. Fold in the actual full1 runtime forms of upstream-tail synchronization, root-release fields, PREPARE `sys.path`/`full_python_identity` normalization, and root-validator spec pinning. Generate both full lanes and the prefix lane cleanly; no `carrier-01`, `run-01`, preflight output, launch intent, or actual evidence is copied.
2. Render `LITERAL-SPEC.json` with both `budget.owned_rss_bytes` and `budget.inner_rss_bytes` = 4294967296, new source aggregate/process pin, current branch/HEAD provenance, and fresh guardian roots. Keep all other budgets and business fields unchanged. Render the root validator only after the spec is final, embedding its actual pin through the generator.
3. Build `R17-RELEASE-CONTRACT.md` and `PREFIX-GATE-DECISION.md`. They rebind the FFD candidate/prefix fields to the new source and a future fresh-prefix independent/root acceptance, name `C01-FULL1-REPLACEMENT-02`, and preserve all other gates. They do not issue acceptance or authority. If this forward rebind cannot be expressed without changing old bytes or dropping a gate, stop.
4. Re-pin capacity acceptance, recipes, reserve admissions, carrier templates, instantiate commands, lane-release contracts, upstream inputs, package manifests, static read pins, reader/schema/profile, source/qualification/R4 receipts, and root-candidate/lane-release fixtures. Future actual prefix/root acceptances are explicit launch blockers. Rehearsal authority is confined to controls and marked non-authoritative; it is never represented as independent/root acceptance.
5. Rerun every control whose input pin changed: RSS/boundary, reader25, writer→row, audit writer, postrun writer, source read path, production gate, final render, and execution closure. Run `instantiate()` in clean controls/full1/full2 copies and verify generated artifacts and pins with `label_submitted=false`. Production lane directories stay free of carriers.
6. Execute complete PREPARE rehearsals in numbered clean preflight copies for controls/full1/full2, including real source capture, cache/tool/sandbox checks, reserve arithmetic, FROZEN, and root-release rendering. Execute the complete root-owned supervisor code path only with an offline fixture outer/worker and fixture authority in the same private rehearsal scope; no production argv, carrier, launchd, native query, PG, or provider is allowed. Record exactly which collaborator is fixed and do not call the result production evidence. A code defect requires r17b, not a patch after seal.
7. Write `RUNTIME-DELTA.json`: fresh runtime fields are limited to F measurements, timestamps/process identities, fresh freeze/root release, actual future acceptances, and declared preflight outputs. All other bytes must match the reviewed static inputs. Any future production preflight is outside WI1.

## 4.1 Static implementation record before seal

The actual environment required a device-only external rebind: the approved declaration targets 16777230, while the current worktree is 16777229. `qualification/EXTERNAL-R17-DECLARATION.json` preserves the original previous-device mapping and changes only current-device fields. The production external reader validated all 1443 transition files and 2898 epoch rows; no inode, size, hash, timestamp, mode, owner, or xattr predicate was relaxed. The same-device reserve assertion remains enforced against 16777229. Current branch provenance is `v25/m1-b1-closeout-2026-11-15` at unchanged HEAD `324ca739…`; no branch switch or Git write occurred.

Static preflight review found and repaired three downstream joins before seal: outer `--evidence-dir` now names each r17 lane's `run-01/guardian` (worker remains `guardian/batch`); all three `--external-binding*` fields name the r17 declaration instead of the stale 16777230 declaration; and embedded PREPARE/root-owned acceptance pins now include the forward-capacity module. `controls/ARGV-AND-ACCEPTANCE-REPAIR-01.json` and `RUNTIME-DELTA.json` bind these changes and their downstream pins. Failed builder/control/preflight attempts are preserved under `attempts/` and are not presented as passing evidence.

Production-lane authority remains pending and non-launchable. Complete PREPARE and root-owned rehearsals passed only in separate private rehearsal copies, with fixture authority and an offline helper outer process. They consumed no prefix/FULL opportunity and started no carrier, launchd job, production PG, provider, or production outer.

## 5. Seal, independent review, and handoff

After all offline controls and rehearsals pass on final bytes, generate `REVIEWABLE-STATIC-INDEX.json`, `FINAL-CAPACITY-SEAL.json`, and `STAGE-RESULT.json` together, then rerun a read-only final-seal verifier. Any post-seal control failure invalidates the package and stops the handoff.

`HANDOFF-R17.md` and `HANDOFF-R17.json` list every deliverable path/size/SHA256, source aggregate/closure hashes, R4 receipt, control receipts, capacity ΔR/new R, free-space observation, prefix decision, and unresolved blockers. The independent reviewer checklist is:

1. Recompute 750/46 and exactly one source delta; check design1792 and historical hashes.
2. Check seven domains and bounded R4 against original predicates and actual receipts.
3. Replay/read the real-code boundary controls, including equal/over limits, regression value, mixed/old thresholds, and comparison-direction mutants.
4. Reconcile all 23 writers and recalculate B/A/D/C/R; verify no default-zero, duplicate charge, or measurement.
5. Diff r17 against r16 static and the four runtime patches; verify clean lanes and every reverse pin.
6. Verify reader25, writer/dispatch/postrun/source/production/final-render/execution-closure controls on final bytes.
7. Verify all instantiate/PREPARE/root-owned rehearsals are private, offline, and fully evidenced; no carrier/launchd/PG/provider was launched.
8. Review `PREFIX-GATE-DECISION.md` and forward contract rebind. Independent/root acceptance of that rebind is required before any prefix; fresh prefix independent/root acceptance is required before FULL1.
9. Recheck seal/index/stage hashes and file modes, then issue independent verdicts if warranted. Root must separately accept source, capacity, package, and contract rebind; all remain pending here.
10. Only a later explicitly authorized root launch sequence may measure fresh F−R, prepare actual prefix, and then consider the unique FULL1. FULL1 acceptance precedes any FULL2; B1 is not released by this package.

## 6. Stop conditions and completion boundary

Stop and report: more than one source delta; counts other than 750/46; writer count/topology other than 23; an unbounded writer; required new capacity measurement; an inexpressible fresh-prefix contract rebind; insufficient space; any post-seal failure; or any required production launch.

WI1 is complete only when the plan/amendment/progress entry, source/closure/R4/qualification, boundary controls, 23-writer inventory and forward-capacity package, clean sealed/indexed/staged r17 package, successful offline rehearsals, prefix decision, and exhaustive reviewer handoff exist. It does not claim independent/root acceptance, production authorization, prefix/FULL execution, B1 release/acceptance, or M1 completion.

## 7. r17b forward packaging revision

The first r17 seal/index/stage artifacts were written before a Markdown-only sealer defect was observed. They are preserved as failed packaging evidence and are not presented as a valid final handoff. `r17b-wi3-rss4gib-01` is therefore the required forward revision, not a runtime hot-patch: it contains a corrected sealer, `R17B-FORWARD-NOTE.md`, a new runtime delta, and fresh seal/index/stage/final-verify/handoff files. The r17 source, qualification, controls, rehearsal evidence, and production-pending lane bytes remain read-only upstream inputs. No production launch occurred in either revision.
