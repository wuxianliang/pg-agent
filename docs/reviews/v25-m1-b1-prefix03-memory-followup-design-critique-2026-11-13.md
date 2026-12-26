# v25 M1 B1 prefix-03 memory follow-up design critique

2026-11-13. Read-only review of the closed memory diagnosis, the prepared finite measurement recipe, the retained-expected/original-guard rules in r2, and narrowly selected source. No runtime, implementation, tests, PG/provider/Oracle, Git, archive, cleanup, shared-plan, coordination, package, failed-evidence, or prepared-recipe changes.

## Disposition

The diagnosis is appropriately bounded: prefix-03 reached original A3 preparation after A2 verification, but the closed evidence does not identify a unique allocating instruction, object family, or reclaimable cycle. The proposed one-shot `gc.collect(2)` is a reasonable **small experimental candidate**, not a diagnosed cure.

Keep A/B as the smallest measurement. Revise the recipe before execution so that it:

1. treats one cold A/B pair as a finite screen, not a causal or production qualification;
2. removes every additive-RSS/production-headroom inference;
3. distinguishes checkpoint timestamps from asynchronous original RSS samples;
4. relies on the original helper child's existing native-profile and exact-frame validation rather than claiming whole-parent-call-chain equivalence;
5. uses explicit stop rules and defers C, D, and matrix surrogates unless a stated diagnostic question remains.

A finite arm completing under the original sampled guards is only `ORIGINAL_PREPARATION_DIAGNOSTIC_COMPLETED`. **Finite pass is not production pass**, not full-worker RSS qualification, and not W3A, FULL, B1, or M1 acceptance.

The actual original Guardian preflight remains the hard blocker: exit 2, 12,649,644,032 free bytes (about 11.8 GiB), 13 GiB required, 1,308,999,680 bytes short. Zero arms, preparers, or helpers ran. This report does not authorize automatic execution when free space changes.

## Established boundary, not object attribution

The closed production evidence establishes:

- 266 commands completed, including the 23 compile commands; command 267 has no intent or row.
- Original A2 verification completed. A3 journal directories are exactly indexes 0..28; the A3 observation/case-set/request artifacts, seals, and AFTER are absent.
- The trigger owned RSS was 2,306,867,200 B against 2,147,483,648 B, an overage of 159,383,552 B. Worker RSS was 2,265,481,216 B, itself 117,997,568 B over the same threshold.
- The earlier `catalog-released-prior-before` sample had owned 610,942,976 B and worker 569,819,136 B. These are process observations, not a persisted object graph or a constant baseline.
- No heap census, interrupt stack, or exact live matrix/proof/receipt graph was captured.

The journal boundary is stronger than a command-count inference, but it still does not prove that index 29's tiny input caused the increase. In the actual loop, `python_observe` and its equality check precede creation of that index's directory (`v25/harness/m1_a3_contracts.py:267-288`). Thus directory 28 bounds progress; it does not identify the exact subsequent interrupted instruction.

The completed independent failure audit does not change these limits or require a second whole-tree audit here.

## Critical findings and precise corrections

### F1 — “A/B discriminate collection effects” overstates one cold pair

A and B omit the exact production retained graphs and allocator history. One execution per fresh process also leaves ordinary process variation, sampling phase, and import/layout differences unresolved. A/B can show whether an effect was observed in these two finite processes; they cannot establish a general GC effect or recreate prefix-03.

**Correction:** describe A/B as a matched finite screen. Run arms sequentially, with identical native interpreter/flags/environment, module import set, input pins, monitoring, and output policy. Import `gc` at the same point in both arms; only B executes the collection. Do not add repetitions to manufacture statistical confidence, and do not call a single B-minus-A RSS difference a byte-sized causal effect outside the observed processes.

### F2 — Production RSS headroom must not be calculated additively

The recipe's “little headroom relative to that boundary” wording is unsafe if implemented as either:

- boundary RSS + cold-arm demand; or
- failure RSS − boundary RSS + a cold-arm A/B delta.

Those calculations assume a constant 569,819,136-B worker residual, identical shared-page accounting, transferable allocator reuse, and reconstructable live roots. None is established. Outer owned RSS and inner command-group RSS also have different scopes; the outer includes its live foreground parent and owned descendants (`v25/harness/m1_b1_outer.py:653-752`), while the inner owner samples its command group (`v25/harness/m1_b1_process.py:665-675`).

**Correction:** explicitly prohibit all such sums as production estimates. Use sample 4926 only as historical context. Compare outer owned RSS with outer owned RSS, and inner group RSS with inner group RSS. Report same-phase and whole-arm observed maxima plus the last sample before any abort. An observed cold A/B delta is descriptive of those arms only. Do not invent a numeric “production headroom” threshold from the missing 266-command payload.

### F3 — Checkpoint markers are not synchronous original Guardian samples

The original Guardian samples on its own cadence; a worker checkpoint does not cause a heartbeat. Calling a marker value “currentRSS at A3-enter” or “currentRSS at collect-after” would silently assign a nearby asynchronous observation to an exact event. Conversely, adding ad hoc sampler calls changes process activity and can change the owned set being measured.

**Correction:** keep the small checkpoint log as monotonic phase timestamps, shallow counts, GC returned count, and GC duration. Join those intervals to the existing original outer heartbeats and inner resource samples without relabelling a nearby sample as instantaneous. Record intervals with no usable sample. Compare observed maxima over matching phase intervals and over the complete arm; sampled maxima are not hard allocation peaks. Remove any requirement for exact point RSS immediately before/after `gc.collect` unless an unchanged original sampling route and an identical A/B schedule are explicitly defined. Do not add IPC, a new monitor, or a new evidence protocol for this purpose.

### F4 — Preserve the helper contract, but do not claim an identical finite parent stack

The required A2 helper is a separate original subprocess. Its existing code already checks recursion limit 1000, integer limit 4300, optimization, and absence of trace/profile hooks (`v25/harness/m1_a2_helper.py:25-40`), and validates the exact internal entry frames `_encode` / optional padding / `observe` / `main` / `<module>` (`v25/harness/m1_a2_helper.py:114-119`). Extra outer ownership does not itself add a Python frame inside that child.

The finite parent nevertheless calls `prepare_a2`/`prepare` through a different Python stack from production `_b1_prior_glue`. Static marker placement cannot make those stacks identical. The in-process A2 profile separately checks interpreter/version, recursion and integer settings, and JSON accelerator identity (`v25/harness/m1_a2_contracts.py:353-389`); it is not proof of production call-chain equivalence.

**Correction:** require the original `helper-primary` profile-before/after, observations, command, and result artifacts; retain the original validation, fixed identity, `blocked=false`, and empty resources. Do not add stack padding, wrappers, tracing, or a second call-depth framework. Record the finite parent route and state precisely that the original helper child frame/profile contract is preserved while whole-parent production call-depth equivalence is not claimed. If exact production stack behavior is the question, only the real prefix can answer it.

### F5 — C/D are ablations with confounds, not object attribution; A3 output identity is path-sensitive

C changes expected lifetime and then performs the same full collection as B. B/C therefore measure the combined consequence of dropping the oracle before collection in a cold process; they do not cleanly partition live-oracle bytes, cyclic garbage, and allocator history. D additionally changes A2 execution history and potentially the imported/resident module set. Neither identifies unique objects.

A2 request, case-set, and expected identities are fixed and must remain exact. In contrast, A3 `prepare` embeds each arm's absolute journal paths in returned requests and `journal-requests.jsonl` (`v25/harness/m1_a3_contracts.py:278-287`). Raw A3 request bytes therefore need not match across fresh output roots or the production root. Normalizing those paths to force equality would hide a real input difference.

**Correction:**

- Keep C optional and label it only an expected-lifetime ablation. It has no first-A2 compare afterward and cannot qualify a spill/restore design.
- Keep D optional and label it only a cold A3 reference. Match imports where practical, but do not infer a unique A2 contribution from D.
- Pin the A3 fixture by its complete original size/SHA from the original profile, not an abbreviated executable checklist value.
- Require per-arm A3 artifact completion, original IDs/counts, and returned-request/path binding. Compare path-independent artifacts across arms where useful; do not require fixed cross-root request-file SHA or introduce a path normalizer or replacement product comparator.

### F6 — The GC candidate is minimal, but its mechanism and r2 boundary must stay exact

The only first candidate should be one full collection immediately after the existing two assignments and before original A3 preparation (`v25/harness/m1_b1_regression.py:21-26`). JSON-like request/coverage objects are ordinarily released by reference counting when acyclic; `gc.collect(2)` can additionally reclaim only unreachable cycles. It cannot release live expected/document/proof/receipt objects, its return count is not bytes, and it does not guarantee allocator return to the OS. Its traversal also remains inside the unchanged 240-second budget.

Do not add GC disabling, thresholds, allocator purge, helper wrapping, or a speculative second collection at the case-phase boundary. The latter touches a different retention question and is not justified by the present measurements.

**r2 scope:** this one-statement B1-local W2A narrow repair fits the existing file, objective, frozen-comparator, and original-guard envelope. It needs no new Oracle, shared-plan rewrite, or routine user-approval flow. The diagnostic recipe itself still is not implementation authorization. A source candidate must receive a new aggregate, rerun the applicable W1/W2 and collection-position/profile controls, and obtain the required new-candidate R4 verification/rebind receipt without carrying over old evidence.

Releasing/spilling expected, changing first-A2 compare semantics, adding case-phase handoff/reload, or adding a second suite-level collection is not this routine W2A correction. Those choices require their own explicit scope decision; expected-ablation C does not authorize them.

### F7 — Stopping rules need to distinguish an unchanged retry from a candidate test

Use the following rules after the original start gate is independently satisfied:

1. **Any infrastructure failure stops the whole measurement.** This includes Guardian/owner cleanup not reaped/GONE with `errors=[]`, monitor or evidence failure, source/profile drift, or loss of ownership. Do not start another arm over an unclean prior chain.
2. **If A fails before the release/collection boundary, do not run B.** B has not yet diverged, so this would repeat the same failing window rather than test GC.
3. **If A fails after that boundary with clean infrastructure, B may run once** after the previous chain is fully cleaned and the original start preflight passes again. B failing stops the GC candidate; no unchanged retry or automatic C/D cascade follows.
4. **If both complete, the production failure was not reproduced.** A B/A difference is only a cold observation, not demonstrated repair. Report the production question as unresolved rather than claiming credible production headroom.
5. **A resource failure followed by B's clean completion is finite support for the candidate only.** It can justify the narrow source candidate and normal controls, not a production PASS. Any later fresh prefix follows the existing W3A release path, not an automatic recipe conclusion.
6. **C is only a targeted diagnostic after A/B leaves the expected-lifetime question material; D only answers whether cold A3 alone is already heavy.** Neither is a fallback repair or a route to another prefix. Do not run them merely because they are listed.
7. Stop every successful finite arm before driver command 267. Do not manufacture an intent, comparison, evaluator result, seal, AFTER, PG state, or production qualification.

A later real W3A prefix must still independently satisfy the original 278-command prior seals with the production 23 compile commands included, evaluators/captures/readsets, explicit AFTER, original owned/inner limits, and clean terminals. FULL1 and FULL2 remain separate fresh qualifications; no finite artifacts migrate into them.

## Remove unnecessary ceremony

- Do not add the proposed matrix-only surrogate to the first measurement. Loading matrix plus 266 command records is not the four exact production graphs and cannot close that gap; it adds IO and allocation without a decisive question.
- Do not add heap census, recursive deep sizing, a generic memory profiler, a new comparison/evidence framework, or another closed-tree audit to this small screen.
- Do not add replacement comparator checks. Original A2 verification, helper validation, A3 frozen-oracle equality, fixed identities, and the existing production comparators remain authoritative.
- Do not repeat arms for cosmetic agreement, weaken the 13-GiB start/8-GiB floor, alter owned/inner 2-GiB limits, or relax frozen 689, comparators, counts, or cleanup rules.

## Final recommendation

Revise the bounded recipe to A/B-first with the metric, profile, identity, and stop corrections above. Preserve the current blocked preflight and failed prefix-03 evidence unchanged. Treat GC as a low-scope hypothesis whose only product candidate is the single existing W2A boundary; if the finite evidence is inconclusive or adverse, stop rather than escalating to expected spill/restore, suite handoff, extra GC sites, or another expensive prefix by default.
