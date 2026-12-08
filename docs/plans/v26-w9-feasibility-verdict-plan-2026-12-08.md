# v26 W9 Feasibility Verdict and Handoff Package — Implementation-Grade Deep Plan

- Date: 2026-12-08
- Status: **planning document only — implementation not started**
- Owner authorization: W9 Deep Plan is authorized; after independent technical Review of this plan, automatic Orchestrate is authorized with **no owner-review gate**.
- Authorization boundary: `spike_only_not_production`
- Planning path disclosure: **degraded direct-source Deep Plan**. RepoPrompt Context Builder failed twice with `Context Builder discovery finished without its MCP route`; per instruction, no further Context Builder/Oracle retry was made. This plan was synthesized directly from curated primary sources and exact local evidence artifacts. This affects planning provenance only; it does not lower W9 evidence requirements.

---

## 0. Objective and non-negotiable posture

W9 is the final v26 exploratory-validation milestone. Its purpose is to adjudicate what the already completed W2–W8 and offline-integration evidence does and does not establish about propositions P1–P5, finalize the failure/open-gap/integration-debt record, and package that result for a future formal-version project.

W9 is **not** a new runtime proof lane. It must not repair old evidence, rerun W2–W8 gates, modify upstream evidence, expand scope, or convert spike results into production readiness. Its output is a controlled document/evidence consistency artifact plus, if warranted by the evidence map, a verdict of feasibility only within explicitly bounded spike scope.

The final verdict document must be useful even if every conclusion is negative or conditional. W9 succeeds by producing an accurate, reviewable, machine-checkable handoff, not by forcing a “feasible” outcome.

---

## 1. Scope, authority, and explicit non-authorizations

### 1.1 In scope

1. Read-only ingestion and pinning of existing W2–W8, integration-adapter, review, conformance, deviation-ledger, contract, design, and planning artifacts.
2. Construction of a source-backed P1–P5 evidence map.
3. Adjudication of each proposition into the controlled categories in §4.
4. A complete failure register covering red runs, FAIL-reviewed runs, known defects, unresolved contradictions, missing probes, and stop conditions.
5. Final v26 open-gap registry, preserving carried gaps rather than closing them by citation.
6. Final integration-debt addendum for D1–D5, including W7/W8 implications and decisions required by a formal-version project.
7. A formal-version handoff package, including machine-readable index, evidence pins, decision log, recommended next steps, and non-authorizations.
8. A document/evidence consistency validator under new `v26/w9` only, with exactly one authoritative command/token.

### 1.2 Out of scope / forbidden

- No production implementation, production enablement, production schema, production roles, production artifact policy, migration, deployment, or release.
- No claim or implication of production readiness.
- No C1/C4/P0/P1 approval.
- No W9 release creation.
- No host imports/WASI/capability implementation.
- No DuckDB, provider, network, or dependency installation.
- No modification, deletion, regeneration, or reinterpretation-in-place of W2–W8 history, evidence, contracts, designs, reviews, handoffs, or conformance artifacts.
- No rerun of upstream gates as a substitute for adjudication.
- No use of `pass-by-citation` to close missing evidence.
- No answering production design questions inside W9; integration debt remains a question/decision register.

### 1.3 Path authority

Writable paths for W9 implementation are limited to:

- `v26/w9/**` (new lane only), including the optional diagnostic-only subtree `v26/w9/.build/w9-dry-evidence/**` created by `W9_DRY_RUN=1`; this subtree is non-authoritative, outside run-scoped evidence, and excluded from handoff, summary hashes, per-path audit, and commit staging as specified in §11.2–§11.4 and §12.4
- `v26/designs/feasibility-verdict-2026-12-08.md` (new verdict document)
- `v26/integration-debt.md` (**append-only W9 finalization addendum**)
- `docs/reviews/v26-w9-conformance-matrix-2026-12-08.md` (new W9 conformance matrix)
- `docs/reviews/v26-w9-deviation-ledger-2026-12-08.md` (new W9 deviation ledger)
- `docs/reviews/v26-w9-*.md` (new independent review artifacts)
- `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md` (only if a reviewed plan correction is required before implementation)

Everything else is read-only. W2–W8 and integration evidence/handoff/review artifacts are protected inputs.

---

## 2. Source hierarchy and contradiction handling

### 2.1 Authority order for adjudication inputs

1. Exact machine artifacts: summary/matrix files, per-case evidence, handoff JSON, review JSON/MD, hashes, protected-input manifests.
2. Final independent review artifacts.
3. Lane READMEs, conformance matrix, and deviation ledgers.
4. Master plan and W1 evidence-status rules.
5. Owner baseline statements in this task (status framing and milestone completion facts).
6. Historical verdicts, addenda, and reviews as context, not automatic truth.

When sources disagree, the disagreement itself becomes an evidence-map row. W9 must not silently choose the more convenient source.

### 2.2 Fixed source pins known at planning time

Current protected-source hashes measured for planning provenance:

| artifact | sha256 at plan time |
|---|---|
| `v26/integration-debt.md` | `614524673e93b17cfad76748dd8f43f365ef187daa7557c02e4d945e9323babf` |
| `docs/plans/v26-exploratory-validation-plan-2026-12-05.md` | `1adc1a158b8db98fde0507e0e667743d347ebe0ccfbad3e9c84a11060d49c611` |
| `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` | `9a82559038b2221fb228eecd186aa2898868b08570a32151a074d1c9e1574ba0` |
| `v26/designs/feasibility-verdict-2026-12-05.md` | `302ce61e7dcc035cb8b187c6d5be8ffe7b30d16e9ea9d4d2f0410cc55bfcdee2` |

W9 must recompute and record all source hashes during implementation rather than trusting this plan as evidence.

### 2.3 Supersession rules

- `v26/designs/feasibility-verdict-2026-12-05.md` is a historical rejection-path verdict written while W4 was red. It is not overwritten. The new W9 verdict must cite it, explain its historical status, and supersede it only as a complete current adjudication.
- The 2026-12-06 supersession addendum changes the machine fact that W4 later became green; it does not by itself close P3, P4, P5, or joint-review questions.
- The W3 gate-defect review is a **historical comparator limitation**, not a standalone authority that decides P2. Its defects reduce the evidentiary weight of W3 comparator outputs and must be disclosed, but W9 adjudicates P2 from the complete evidence map, including W7 narrow re-proofs and explicit residual risk.
- Owner statements that lanes are green/reviewed settle milestone status, not the technical scope of what each lane proves.

---

## 3. Evidence inventory baseline

The implementation must turn this table into a machine-readable inventory and verify every path/hash. “Independent review” means a separately written review artifact, not merely a rerun.

| lane | final authoritative run / artifact | recorded result | key hashes / artifacts | review status | evidentiary caveats |
|---|---|---|---|---|---|
| W2 / P1 | `w2-20261205T030153Z-27505x711000`; independent rerun `w2-20261205T030734Z-37372x945000` | exit 0, pass 66, fail 0, missing 0 | `v26/w2/evidence/<run>/summary.json`; input/output hashes independently recomputed in probe | no separate independent review artifact identified | strong scratch/zero-import evidence; no production artifact policy, roles, permissions, Linux, external refs, host imports, production idempotency preimage |
| W3 / P2 | `w3-20261205T065150Z-96589x299000`; handoff points at rerun `w3-20261205T065602Z-7313x989000` | both pass 2100, fail 0, missing 113 preauthorized | W3 summary/handoff/evidence; `docs/reviews/v26-w3-gate-defects-2026-12-05.md` | defect review verdict reject: “gate green invalid, doc facts confirmed” | comparator defects R01–R05 unrepaired; green has reduced evidentiary weight; handoff provenance mismatch must be disclosed |
| W4 / P3 write authority | `w4-20261205T203321Z-59514x324000` | exit 0, pass 1093, fail 0, missing 9 preauthorized | summary sha256 `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`; handoff sha256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9` | repair closeout/Oracle adjudications exist; no W7/W8-style fresh independent implementation review identified at plan time | 16 prior red runs preserved; literal successful-holder × seal-scanner overlap `W4-MISS-17/18` remains unproven by construction and was substituted by adjudicated drain chain |
| W5 / P3 inverse/retirement | `w5-20261206T055651Z-62778x419000` | exit 0, pass 33, missing 0, NA 1 | summary sha256 `9d9d52d5b9313ae8d566e16851f1052be7c7265bd38a0603e0c9a926326893d6`; handoff sha256 `4c1da5b39c28248823d9207aa44341c73ec092eb698ccecf5522a6b8be0bb267` | authorization/launch/closeout artifacts exist; no independent implementation review artifact identified at plan time | scratch scope, fake/scripted executor, fixture surrogates, no real external settlement or production roles/schema |
| W6 / P4 | `w6-20261206T183938Z-20241x904000` | exit 0, pass 58, fail 0, missing 0, NA 3 | summary sha256 `c17b1ab2da5f88090cffdf3b06f1ac8c2c6cc6e54e7384503a24b21cba1d523d`; handoff sha256 `b42a3e469b485caf79959111961407323c77c4a5d8ea32a3b98ee9d8c06a455a` | final plan review and Oracle semantic adjudications exist; no final implementation review artifact identified at plan time | C17/C++20 share one ABI/engine, but both LLVM/Clang-family; toolchain independence `W6-MISS-09`/DEV-W6-04 remains open |
| integration adapter | `integration-20261207T152704Z-34454x617822` | 141 pass, 0 fail, 0 missing, 1 NA of 142 expanded cases | summary sha256 `5607e0a401376473b475251bd0961a32a623fbedcdfb33a77e2814d8e28f278d`; handoff sha256 `9574e85e0a79a0a1239c8355485ec80fe25fd632d1b0571ba4435f61c537183b`; review sha256 `571170ba99b748765841a95a0ce797d4e8a9a59e9a2af17f825b33f5adcacc86` | independent review PASS | offline adapter only; no PostgreSQL executor/catalog/trust-chain integration |
| W7 / joint composition | `w7-20261207T190913Z-92515x722662` | exit 0, 44/44 pass | summary sha256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249`; handoff sha256 `fe9602a020725d5ca6a1802247308d1e65efbcaff9ce05e702b22f73f9d740bb`; review sha256 `1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba`; final commit `3065513` | independent final review PASS | proves host-mediated composition only; no real host imports/capability/callback/reentry semantics |
| W8 / P5 | `w8-20261208T052014Z-1478xfa7357` | exit 0, 32/32 pass, miss counters zero | matrix-summary file sha256 `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25`; internal canonical sha256 `e27f4d15d4e4b698caf3ce0ed31047fd6cb81ee94a07e44ba668de711cd6ea58`; handoff sha256 `c58fba7844b0e6a9352d6da712ede645465baef6d4c54bf28f375c6ce4471af8`; review sha256 `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a`; final commit `26e4b44` | independent implementation review PASS | transaction-boundary scratch PostgreSQL only; no in-backend wasm executor crash semantics, no production compensation executor, no multi-connection concurrent crash matrix |

The W9 evidence-map builder must also enumerate all evidence directories, including red/incomplete runs, not only final green runs.

---

## 4. W9 verdict method

### 4.1 Controlled verdict categories

Each proposition P1–P5 receives exactly one category:

1. `feasible_spike_only` — direct positive evidence and at least one actually executed adversarial vector both exist, final artifacts are internally consistent, no unresolved falsifier blocks the claim, and all limitations are explicit. This is not production feasibility.
2. `conditionally_feasible_spike_only` — material positive/adversarial evidence exists, but the proposition is feasible only under explicitly stated narrow conditions or substitutions. Examples of possible conditions include host-mediated rather than guest-import composition, C/C++ but not independent toolchains, or transaction-boundary rather than in-backend wasm crash semantics. The final verdict must not preselect these examples before the evidence map.
3. `not_feasible_observed_in_spike` — a valid adversarial/falsification vector demonstrated failure of the proposition as scoped, and no repaired, exact, authoritative green evidence superseded that failure.
4. `insufficient_evidence` — required positive or adversarial evidence is missing, untraceable, contradictory, incomplete, or cannot be weighed without speculation.

A proposition may also carry subclaim-level annotations (`supported`, `not_proven`, `out_of_scope`, `open_gap`) even when the top-level category is one of the above.

### 4.2 Evidence classes and weights

W9 assigns every cited artifact one class:

- `A_direct_reviewed`: final gate/evidence plus independent PASS review.
- `B_direct_unreviewed`: final gate/evidence green but no separate independent review artifact.
- `C_contested`: evidence whose comparator/provenance is known defective or internally inconsistent; usable only with explicit weight reduction.
- `D_corroborating`: joint/integration/adaptor evidence that re-proves a narrow dependency but does not close upstream scope.
- `E_counterevidence`: red, FAIL-reviewed, incomplete, contradiction, or missing-probe record.
- `F_context`: plans/designs/debt/docs that frame meaning but do not themselves prove runtime behavior.

Rules:

- `A` outranks `B`; both outrank narrative-only `F`.
- `C` can support limited observations but cannot silently carry a required positive/adversarial burden without disclosure.
- `D` may satisfy a narrow dependency only when the exact behavior re-proven is named and mapped.
- `E` never disappears because a later green exists; it is closed only as `closed_by_repair` or remains `open_limitation`/`open_contradiction`.
- No document may claim production readiness regardless of class.

### 4.3 Positive + adversarial requirement

For each proposition, W9 must identify:

1. At least one positive runtime artifact showing the intended behavior.
2. At least one actually executed adversarial vector that could have detected violation and did pass/fail-closed as designed.
3. The exact case IDs or matrix cells for both.
4. Whether any required vector was substituted, not hit, skipped, NA, or missing.
5. Whether controls merely demonstrate harness sensitivity (useful) or directly prove proposition behavior (stronger).

`not-applicable` is not pass. Missing evidence is not pass. Preauthorization of missing evidence explains scope but does not erase the gap. A control that detects misuse is adversarial evidence only for the specific misuse class it exercises.

### 4.4 Evidence-map-first rule

The verdict must not be predetermined. Implementation order is fixed:

1. Inventory and hash all artifacts.
2. Build the evidence map and failure/open-gap registers.
3. Map positive/adversarial/counterevidence to each proposition.
4. Only then assign categories.
5. Independent reviewer must be able to recompute the chain from machine-readable index to verdict language.

If the evidence map cannot support a category without judgment calls, the default is `insufficient_evidence` or a conditional category with the judgment explicitly recorded — never an unconditional pass.

### 4.5 Contradiction adjudication rules

- **W3/P2:** treat final green as `C_contested` because R01–R05 comparator defects are unrepaired. Identify exactly which P2 behaviors W7 re-proved (`zero-import success`, trap/fresh instance, budget fail-closed, invalid budget rejected before guest, backend survival). Do not claim W7 re-proves the entire W3 trap/PG-ERROR/cancel matrix unless exact case mapping exists.
- **W4/P3:** treat final green as repaired evidence but preserve all red-run history. Explicitly adjudicate whether the W4 drain-chain substitute plus W5 inverse evidence is enough for spike-level P3 despite missing literal overlap `W4-MISS-17/18`.
- **W6/P4:** distinguish “two language surfaces” from “independent compiler/toolchain ecosystems.” C17/C++20 evidence may support the narrow language wording but cannot close `W6-MISS-09`.
- **W7/joint:** classify as host-mediated composition. It can corroborate P1/P2/P4 interactions, but it is not evidence for real host imports, capabilities, callbacks, or reentry.
- **W8/P5:** adjudicate transaction-boundary recovery only. The implementer must inspect final W8 evidence and record whether the COMMIT-in-flight committed branch was actually hit. If not hit, that is a required missing probe/limitation, not a pass.
- **Offline integration:** corroborates admission/budget/ABI/freshness/outcome-preservation shape only. It cannot prove PostgreSQL executor/catalog/trust-chain integration.

### 4.6 Required verdict schema per proposition

For each P1–P5 the verdict document must contain:

```yaml
proposition: P1
category: feasible_spike_only|conditionally_feasible_spike_only|not_feasible_observed_in_spike|insufficient_evidence
scope_statement: exact narrow claim
positive_evidence: [artifact/case references]
adversarial_evidence: [artifact/case references]
counterevidence: [red/fail/contradiction references]
substitutions_or_missing_vectors: [explicit list]
proves: [bullets]
does_not_prove: [bullets]
residual_risks: [bullets]
formal_version_conditions: [decisions/tests required later]
confidence: high|medium|low
```

---

## 5. P1–P5 evidence-matrix baseline

This matrix is an input baseline, not the final verdict.

### 5.1 P1 — fresh isolated guest state per step/attempt

| aspect | evidence | what it proves | what it does not prove | residual risk |
|---|---|---|---|---|
| final positive | W2 final `w2-20261205T030153Z-27505x711000`, rerun `w2-20261205T030734Z-37372x945000`, 66/66 pass | fresh Store/Instance per step/attempt in zero-import scratch setting; memory/global/table/handle freshness probes pass | production artifact policy, external references, roles/permissions, Linux deployment, host imports/capabilities, production idempotency preimage | no independent review artifact comparable to W7/W8; evidence is scratch/fixture based |
| adversarial | W2 tamper fail-closed cases for artifact/cwasm/build-coordinate trust chain; zero-import ABI enforcement; known-reuse control detects inherited state | specific tampering/reuse violations are detected before or during isolated execution | arbitrary malicious supply chain, production signatures, multi-tenant host policy | coverage limited to implemented vectors |
| corroborating | integration adapter final `integration-20261207T152704Z-34454x617822`; W7 final `w7-20261207T190913Z-92515x722662` | offline admission/freshness probes and host-mediated fresh instance composition | real PostgreSQL executor integration, host-import isolation | pass-by-citation prohibited; only exact mapped behaviors count |

### 5.2 P2 — trap/ERROR/cancel do not kill backend

| aspect | evidence | what it proves | what it does not prove | residual risk |
|---|---|---|---|---|
| positive | W3 final `w3-20261205T065150Z-96589x299000` / rerun `w3-20261205T065602Z-7313x989000`, pass 2100 missing 113 preauthorized | broad scratch matrix observed backend survival across many rows | production SQL surface, full valid timing matrix, complete comparator correctness | green is contested due R01–R05; handoff provenance mismatch |
| adversarial | W3 trap/error/cancel rows, invalid-budget rows, backend-survival rows | some failure classes were exercised | exact validity of every comparator classification cannot be assumed because defects are unrepaired | defective admission, artifact verification, stop/close, timing, and schema validation comparators can inflate or misclassify evidence |
| corroborating | W7 final re-proves narrow direct dependencies: zero-import success, trap/fresh instance, budget fail-closed, invalid budget rejected before guest, backend survival | selected P2-adjacent behaviors under joint composition | full W3 matrix, PG ERROR/cancel taxonomy, production executor | cannot use W7 as blanket closure of W3 defects |

### 5.3 P3 — PG-row authority, no bypass writes, exact inverse replay

| aspect | evidence | what it proves | what it does not prove | residual risk |
|---|---|---|---|---|
| write authority positive/adversarial | W4 final `w4-20261205T203321Z-59514x324000`, pass 1093 fail 0 missing 9 | write-surface closure, no detected bypass writes, authority-lock retention, concurrency under lock, deterministic inverse constructs, strict `seq DESC`, append drain chain | production schema/roles, complete RetirementTx, external compensation, ordinary-reader isolation, owner repair, retention/GC | literal successful-holder × seal-scanner direct overlap `W4-MISS-17/18` not proven by construction |
| inverse/replay positive/adversarial | W5 final `w5-20261206T055651Z-62778x419000`, pass 33 missing 0 NA 1 | A→B→C stale inverses blocked, inverse replay reclaims only own contribution, unknown not auto-retried, exact retry/adopt semantics, retirement lock order, zero unauthorized residue | real external settlement, production roles/schema, complete generality, production executors | fake/scripted executor and fixture surrogates narrow the claim |
| crash/recovery corroboration | W8 final `w8-20261208T052014Z-1478xfa7357` | transaction-boundary atomic effect/receipt/inverse writes and strict descending retirement consumption under scratch backend kill | in-backend wasm crash, production compensation, concurrent multi-connection crash matrix | depends on transaction-boundary scope only |

### 5.4 P4 — at least two languages share one ABI/engine

| aspect | evidence | what it proves | what it does not prove | residual risk |
|---|---|---|---|---|
| positive | W6 final `w6-20261206T183938Z-20241x904000`, 58 pass/0 fail/0 missing/3 NA | C17 and C++20 bodies share frozen zero-import `step` ABI and execute in one wasmtime Engine instance | independent compiler ecosystems, other frontends, host imports/WASI, PostgreSQL host/catalog integration, performance, production fingerprint inputs | both languages are LLVM/Clang-family; toolchain independence remains open |
| adversarial | W6 ABI-negative cases rejected before guest entry; semantic-negative control detected | ABI violations and semantic mismatch are detectable in scratch harness | arbitrary language safety, production toolchain diversity, supply-chain validation | restricted C++ runtime and non-production fingerprints |
| corroborating | W7 host-mediated dual-language chain | C and C++ outputs can be composed host-side in scratch PostgreSQL transaction | guest-visible host import/capability/callback composition | composition semantics are narrower than possible formal-version expectations |

### 5.5 P5 — crash recovery without duplicate effects/lost inverses/retrying unknown

| aspect | evidence | what it proves | what it does not prove | residual risk |
|---|---|---|---|---|
| positive/adversarial | W8 final `w8-20261208T052014Z-1478xfa7357`, 32/32 pass, independent review PASS | scratch PostgreSQL transaction-boundary crash behavior under real backend SIGKILL; atomic effect/receipt/inverse writes; reconcile semantics; strict descending retirement consumption; unknown retention/no automatic retry; idempotency conflict | in-backend wasm executor crash semantics, production compensation executors, multi-connection concurrent crash matrix, production readiness | COMMIT-in-flight committed branch may not have been hit; must be inspected and explicitly recorded |
| prior failure | W8 prior `w8-20261208T043927Z-4553xb68411` FAIL | exposes missing W8W-02 crash pod and W1 multiset/`target_delta` semantic errors in earlier implementation | does not invalidate final repaired behavior by itself | must remain in failure register as closed-by-repair only if final evidence covers the defect |
| corroborating | W5 unknown/retirement semantics | non-crash inverse/unknown semantics | crash-window semantics | not a substitute for W8 |

---

## 6. Failure and contradiction register requirements

### 6.1 Register schema

Every entry must use:

```yaml
id: FR-###
kind: red_run|fail_review|known_defect|unresolved_contradiction|missing_probe|stop_condition
source_refs: [exact paths/run ids/case ids]
observed_status: red|fail|incomplete|contested|missing
disposition: closed_by_repair|open_limitation|open_contradiction|accepted_scope_limit|stop_condition_active
repair_or_final_evidence_refs: [optional]
impact_on_P1_P5: [P1..P5]
notes: concise factual note
```

### 6.2 Red/incomplete runs that must be enumerated

The implementation must verify exact status/counts from artifacts and include at least the following exact runs:

**W2 red/incomplete sequence (superseded by final green; documentation incomplete for some intermediate states):**

- `w2-20261205T023710Z-52142x458000` — fail 0, missing 64, pass 0
- `w2-20261205T023819Z-58731x833000` — fail 0, missing 64, pass 0
- `w2-20261205T023944Z-63002x786000` — fail 8, missing 34, pass 22
- `w2-20261205T024109Z-66824x118000` — fail 5, missing 32, pass 27
- `w2-20261205T024206Z-69744x724000` — fail 11, missing 7, pass 46
- `w2-20261205T024237Z-71345x914000` — fail 11, missing 3, pass 50

W2 intermediate green runs (`024338` through `030110`) are superseded non-authoritative history; the final authoritative run is `030153` plus rerun `030734`.

**W3 red/fail sequence before later green artifacts:**

- `w3-20261205T052514Z-41722x696000` — missing 113, pass 0
- `w3-20261205T052739Z-45848x265000` — missing 113, pass 0
- `w3-20261205T053117Z-48525x372000` — missing 113, pass 0
- `w3-20261205T053423Z-53500x939000` — missing 113, pass 0
- `w3-20261205T053925Z-62700x524000` — missing 113, pass 0
- `w3-20261205T060513Z-5308x832000` — missing 113, pass 0
- `w3-20261205T060539Z-6539x210000` — missing 113, pass 0
- `w3-20261205T060613Z-7575x571000` — missing 113, pass 0
- `w3-20261205T060622Z-8200x513000` — missing 101, pass 360
- `w3-20261205T060937Z-14004x303000` — fail 3, missing 90, pass 368
- `w3-20261205T061001Z-15033x621000` — missing 90, pass 393
- `w3-20261205T061219Z-21290x456000` — missing 78, pass 753
- `w3-20261205T061525Z-26339x493000` — missing 66, pass 1083
- `w3-20261205T061601Z-28283x060000` — missing 96, pass 1083
- `w3-20261205T062211Z-38831x839000` — fail 8, missing 74, pass 1097
- `w3-20261205T062302Z-41883x792000` — fail 2, missing 103, pass 1422
- `w3-20261205T063038Z-58445x468000` — missing 113, NA 21, pass 1959
- `w3-20261205T065006Z-94182x702000` — fail 5, missing 113, pass 1822

Intermediate W3 pass runs `063246`, `063445`, `063718`, `064428` are superseded by `065150`/`065602` and remain subject to the same comparator-defect limitation.

**W4 red sequence before final green:**

- `w4-20261205T094330Z-13643x353000` — fail 4, missing 45, pass 10
- `w4-20261205T094448Z-23803x178000` — fail 4, missing 45, pass 10
- `w4-20261205T094525Z-25720x558000` — missing 36, pass 23
- `w4-20261205T094630Z-33217x461000` — missing 35, pass 24
- `w4-20261205T095123Z-67790x531000` — fail 3, missing 47, pass 9
- `w4-20261205T095158Z-70208x459000` — missing 20, pass 39
- `w4-20261205T095244Z-74240x381000` — missing 16, pass 43
- `w4-20261205T101359Z-2952x325000` — missing 16, pass 43
- `w4-20261205T104323Z-12605x014000` — fail 100, missing 91, pass 594
- `w4-20261205T105048Z-33534x273000` — fail 50, missing 11, pass 724
- `w4-20261205T125151Z-81757x152000` — fail 182, missing 89, pass 768
- `w4-20261205T125932Z-2603x136000` — fail 122, missing 7, pass 910
- `w4-20261205T135323Z-41196x239000` — fail 101, missing 12, pass 974
- `w4-20261205T140531Z-72855x495000` — fail 40, missing 12, pass 1035
- `w4-20261205T141521Z-82917x493000` — fail 42, missing 9, pass 1051
- `w4-20261205T165849Z-78643x235000` — missing 12, pass 1060

These are closed by repair only insofar as final `w4-20261205T203321Z-59514x324000` passes; their negative history remains part of the formal-version risk picture.

**Other red/FAIL-reviewed runs:**

- `w6-20261206T152452Z-6251x342000` — incomplete serialization crash; closed by repair green `w6-20261206T183938Z-20241x904000`, not a completed `RESULT FAIL`.
- `integration-20261207T124521Z-12980x423223` and `integration-20261207T134656Z-99523x792372` — pre-final incomplete/failed integration attempts; final reviewed green is `integration-20261207T152704Z-34454x617822`.
- `w7-20261207T184459Z-63364x27fa79` and `w7-20261207T190326Z-86580xf44c17` — pre-final red/incomplete attempts; final reviewed green is `w7-20261207T190913Z-92515x722662`.
- `w8-20261208T043927Z-4553xb68411` — FAIL due missing W8W-02 crash pod and W1 multiset/`target_delta` semantic errors; superseded by final reviewed green `w8-20261208T052014Z-1478xfa7357` only after validator confirms final coverage.

### 6.3 Known defects and contradictions that must remain visible

1. **W3 comparator defects R01–R05** — unrepaired; historical comparator limitation. They affect weight, not automatic proposition verdict:
   - R01: any `!result.ok` counted as admission fail-closed.
   - R02: install cache verifies only `source_digest`, not artifact SHA/bytes.
   - R03: scratch PostgreSQL stop/close failures do not make gate red.
   - R04: invalid-timing documents skipped and attempt ceiling off by one.
   - R05: SQL surface does not validate/qualify schema.
2. **W3 handoff provenance mismatch** — README/matrix/ledger cite `065150`, handoff points at `065602`.
3. **W4 literal overlap gap** — `W4-MISS-17/18`; substituted by adjudicated drain chain, not directly proven.
4. **W6 toolchain-independence gap** — `W6-MISS-09`/DEV-W6-04 never pass in W6.
5. **Offline integration gap** — adapter is not PostgreSQL production integration.
6. **W8 COMMIT committed branch uncertainty** — final evidence must be inspected; if not hit, record as missing probe/scope limit.
7. **No production inference** — every lane is spike-only despite final green status.

### 6.4 Stop conditions

Implementation must stop before gate/handoff if any occur:

- a required source artifact is absent, unreadable, or hash-unstable;
- verdict/index schema cannot represent required uncertainty without omission;
- a proposition would need production design decisions to resolve;
- W2–W8 protected input mutation is detected;
- validator implementation itself cannot run offline with frozen dependencies;
- independent review fails and cannot be corrected without scope expansion;
- any claim requires network/provider/dependency installation or production infrastructure.

---

## 7. Open-gap registry

### 7.1 Carried gaps that must remain open

The final registry must include the exact IDs and status. No W9 document may close these by citation.

| gap | required W9 status | meaning |
|---|---|---|
| `W6-MISS-02..08` | `open_carried` | PostgreSQL integration, host imports/WASI, other frontends, performance, runtime/fingerprint restrictions, and related W6 scope gaps as recorded in lane ledger |
| `W6-MISS-09` | `open_carried` | toolchain independence is never proven by W6 |
| `V26-INT-MISS-01` | `open_carried` | global/table freshness not fully covered |
| `V26-INT-MISS-02` | `open_carried` | deallocation/RSS/resource-release questions open |
| `V26-INT-MISS-03` | `open_carried` | diagnostic serialization accounting open |
| `V26-INT-MISS-04` | `partially_advanced_not_closed` | crash-time evidence retention partially advanced by W8 pod/log capture; transactional multi-file complete summary and harness-crash completeness remain open |
| `V26-INT-MISS-05` | `open_carried` | wasmtime post-trap/kill-region deviations open |
| `W8-MISS-01` | `open_carried` | in-backend wasm executor does not exist; no wasm-layer in-backend crash semantics |
| `W8-MISS-02` | `open_carried` / possibly `missing_probe_confirmed` after inspection | COMMIT-in-flight committed/rolled-back branches not controllable; both branches not guaranteed in one run |
| `W8-MISS-03` | `open_carried` | fixture-constructed inverse/settlement/intent semantics and fake executor send are not production compensation execution |
| `W8-MISS-04` | `open_carried` | single backend/postmaster scratch, not multi-connection concurrent crash matrix |

The implementer must quote the canonical text from the upstream ledgers where available and not paraphrase away meaning.

### 7.2 W9-specific gaps/limits to add

Expected IDs, to be created in the W9 deviation ledger:

- `W9-MISS-01`: W9 is document/evidence adjudication only; it does not execute upstream runtime vectors.
- `W9-MISS-02`: some W2/W3 process history is incompletely documented in closeout artifacts even where local evidence directories exist.
- `W9-MISS-03`: W2–W6 do not all have separate final implementation-review artifacts comparable to integration/W7/W8; W2 has no separate review artifact, W5 has no independent implementation-review artifact identified, and W6 plan/semantic reviews are not final implementation reviews. Evidentiary weight is therefore uneven even where final gates are green.
- `W9-MISS-04`: W3 comparator green remains contested; W9 can weigh it but cannot repair it.
- `W9-MISS-05`: verdict confidence is limited by offline/scratch/fake-executor boundaries and cannot be converted into production assurance.

Additional gaps discovered during implementation receive sequential IDs and must be machine-registered.

---

## 8. Integration-debt D1–D5 finalization

### 8.1 Principle

`v26/integration-debt.md` remains a register of questions and formal-version decisions, not answers. W9 finalization is an **append-only addendum**. Existing sections must remain byte-identical except for the appended addendum unless independent review identifies a formatting-only correction that does not alter meaning.

### 8.2 Required addendum structure

For each debt item D1–D5:

```yaml
debt_id: D1
original_questions_preserved: true
w7_implications: [...]
w8_implications: [...]
formal_version_decisions_required: [...]
explicitly_not_decided_in_v26: [...]
evidence_refs: [...]
```

### 8.3 Minimum content requirements

1. **D1 — ledger/composition identity and single write authority**
   - W7 shows host-mediated composition can use pinned body-chain inputs/outputs under scratch authority.
   - W8 shows transaction-boundary authority-first locking and recovery journaling in scratch.
   - Formal version must decide canonical chain/step/attempt identity, singleton vs run-scoped evidence registries, and the single writer/authority model.

2. **D2 — receipt/effect-journal mapping**
   - W7 proves scratch effect/receipt atomicity for host-mediated chain steps.
   - W8 proves atomic effect/receipt/inverse transaction-boundary behavior and reconcile journals.
   - Formal version must decide durable receipt schema, observer projections, self-contained identity fields, idempotency-key ownership, and exact receipt/effect cardinality.

3. **D3 — host-import callback registration/context/capability/budget boundary**
   - W7 explicitly does not implement guest-visible host imports; therefore D3 remains almost entirely open.
   - W8 does not advance host-import semantics.
   - Formal version must decide whether host-mediated composition is sufficient or whether real imports/callbacks are required; if required, define registration, context, capabilities, budget accounting, reentry/firewall semantics.

4. **D4 — L3 host responsibilities and v25 reuse boundary**
   - W7/W8 clarify what scratch host orchestration can do, but do not settle reuse of v25 host/runtime components.
   - Formal version must decide ownership of admission, catalog, executor lifecycle, recovery, evidence retention, artifact trust, and migration boundaries.

5. **D5 — migration/coexistence path from v24/v25 to formal version**
   - W7/W8 provide risk evidence but no migration implementation.
   - Formal version must decide coexistence, schema migration, artifact migration, evidence compatibility, rollback, and operational cutover.

6. **W5 addendum questions preserved**
   - run-scoped immutable vs singleton handoff/evidence registries;
   - fixture-injected vs runtime-produced evidence typing;
   - self-contained identity fields in observer projections;
   - strict lock-tier evidence schemas.

The addendum must say explicitly which questions are informed but not answered.

---

## 9. Handoff package contract

### 9.1 Audience

Primary audience: future formal-version owner, architects/designers, implementers, reviewers, and risk owners. Secondary audience: auditors reconstructing what v26 did and did not prove.

### 9.2 Required package files

The final handoff package consists of:

1. `v26/designs/feasibility-verdict-2026-12-08.md` — human-readable final P1–P5 verdict, explicitly superseding the 2026-12-05 verdict as current adjudication while preserving it as history.
2. `v26/w9/evidence/<run-id>/index.json` — machine-readable master index.
3. `v26/w9/evidence/<run-id>/evidence-map.json` — proposition/case/artifact mapping.
4. `v26/w9/evidence/<run-id>/failure-register.json` — failure/contradiction register.
5. `v26/w9/evidence/<run-id>/open-gap-registry.json` — open gaps and statuses.
6. `v26/w9/evidence/<run-id>/integration-debt-delta.json` — machine-readable debt implications and required decisions.
7. `v26/w9/evidence/<run-id>/source-pins.json` — exact source paths, hashes, sizes, artifact classes, and protected-input status.
8. `v26/w9/evidence/<run-id>/verdict.json` — machine-readable P1–P5 verdict schema.
9. `v26/w9/evidence/<run-id>/decisions.json` — actual W9 verdict, evidence, gap, debt, and scope-boundary decision log under §9.3.1; this is an implementation deliverable, not the planning log in §15.
10. `v26/w9/evidence/<run-id>/next-steps.json` — source-backed recommendations under §9.3.2, with formal-version prerequisites separated from optional follow-up.
11. `v26/w9/evidence/<run-id>/summary.json` — validator result/counts and artifact hashes, including `decisions.json` and `next-steps.json`.
12. `v26/w9/handoff/<run-id>.json` — written only on gate green.
13. `v26/w9/README.md` — lane overview, authoritative run index, usage, caveats, and links to the decision log and recommended next steps.
14. a new W9 conformance matrix and W9 deviation ledger.
15. Independent review artifact(s) under `docs/reviews/v26-w9-*.md`/`.json`.

The human-readable forms of both B1 deliverables are mandatory sections of `v26/designs/feasibility-verdict-2026-12-08.md`: `## W9 Decision Log` and `## Recommended Next Steps`. Each must render the corresponding machine artifact without losing IDs, statements, classifications, rationales, evidence/source references, debt/gap links, or non-authorization language. Links alone do not satisfy the human-readable requirement.

### 9.3 Machine-readable index minimum schema

```json
{
  "schema_version": "v26-w9-index-v1",
  "run_id": "w9-...",
  "authorization_boundary": "spike_only_not_production",
  "created_utc": "...",
  "source_pins": [{"path": "...", "sha256": "...", "bytes": 0, "class": "A_direct_reviewed"}],
  "propositions": {
    "P1": {"verdict_ref": "verdict.json#/P1", "evidence_refs": [], "gap_refs": []}
  },
  "decision_log_ref": "decisions.json",
  "recommended_next_steps_ref": "next-steps.json",
  "documents": {
    "verdict_md": {"path": "...", "sha256": "..."},
    "decision_log_md": {"path": "...", "sha256": "...", "anchor": "#w9-decision-log"},
    "recommended_next_steps_md": {"path": "...", "sha256": "...", "anchor": "#recommended-next-steps"}
  },
  "non_authorizations": ["production_readiness", "C1_C4_P0_P1_approval", "w9_release", "dependency_installation"],
  "review": {"status": "pending|pass|fail", "artifacts": []}
}
```

#### 9.3.1 Decision-log artifact (`decisions.json`)

The machine decision log must contain an object per actual W9 decision, using stable sequential IDs (`W9-DEC-001`, etc.):

```yaml
schema_version: v26-w9-decisions-v1
run_id: w9-...
authorization_boundary: spike_only_not_production
decisions:
  - id: W9-DEC-001
    kind: verdict_adjudication|evidence_weight|gap_disposition|debt_finalization|scope_boundary
    subject: P1|P2|P3|P4|P5|gap-id|D1..D5|W9
    question: decision actually adjudicated by W9
    decision: concrete outcome, including deferral where W9 deliberately leaves a formal question open
    rationale: why the pinned evidence supports this outcome
    source_refs: [source-pins.json entries and/or evidence-map.json JSON pointers]
    verdict_refs: [verdict.json pointers, when applicable]
    gap_refs: [open-gap-registry.json pointers, when applicable]
    debt_refs: [integration-debt-delta.json pointers, when applicable]
    status: decided|deferred_to_formal_version
    non_authorization: explicit statement that this decision grants no implementation or production authority
```

Coverage is substantive, not a link-only exercise: at least one `verdict_adjudication` decision is required for each P1–P5 and must state that proposition's actual category and evidentiary basis. Include actual evidence-weight choices (including contested/substituted evidence), gap dispositions, and at least one `debt_finalization` decision for each D1–D5 recording the W9 implications/boundary and whether the associated formal-version question remains deferred. A `deferred_to_formal_version` entry is valid only when W9 actually decides what is deferred and why; it must not present an unresolved formal question as answered. The planning decisions in §15, `formal_version_decisions_required`, and a link to the debt delta are not substitutes for this artifact.

#### 9.3.2 Recommended-next-step artifact (`next-steps.json`)

The machine recommendations must use:

```yaml
schema_version: v26-w9-next-steps-v1
run_id: w9-...
authorization_boundary: spike_only_not_production
recommendations:
  - id: W9-NEXT-001
    classification: formal_version_prerequisite|optional_follow_up
    action: bounded recommendation, not an instruction or authorization
    rationale: source-backed reason
    source_refs: [source-pins.json entries, evidence-map.json pointers, gap/debt/verdict pointers]
    addresses:
      proposition_refs: [P1..P5 or verdict.json pointers]
      gap_refs: [open-gap-registry.json pointers]
      debt_refs: [integration-debt-delta.json pointers]
    depends_on: [W9-NEXT IDs]
    non_authorization: explicit recommendation-only/no-implementation-authority statement
```

Every `formal_version_conditions` entry in `verdict.json` and every D1–D5 `formal_version_decisions_required` item must be covered by at least one `formal_version_prerequisite` recommendation, directly or through an explicit `addresses` mapping to a prerequisite that names that item. Each recommendation must resolve to exact package sources; optional work must be labeled optional and cannot stand in for an uncovered prerequisite. Recommendations may propose future design, probes, toolchain diversity, production architecture, or migration planning only as bounded, non-authorizing follow-up.

### 9.4 Required consumer workflow for a future formal-version project

The handoff must include a “how to consume this package” section:

1. Start with `verdict.json` and human verdict MD.
2. Read `decisions.json` and the verdict's `## W9 Decision Log` section to see the actual W9 verdict/evidence/debt judgments and their source-backed rationales.
3. Inspect `open-gap-registry.json` before reusing any claim.
4. Treat every `formal_version_conditions` item as unresolved work; use `next-steps.json` and the verdict's `## Recommended Next Steps` section to distinguish formal-version prerequisites from optional follow-up.
5. Use `source-pins.json` to fetch exact evidence instead of trusting summaries.
6. Use D1–D5 debt delta as design-question input; do not treat it as design decisions.
7. Do not import spike code as production code without fresh design, review, and gates.

### 9.5 Recommended-next-step rules

Recommended next steps are mandatory handoff content, not an informal appendix. They may include formal-version design questions, missing probes, toolchain diversity work, production architecture work, or migration planning. Each must be traceable through `next-steps.json` to exact evidence, verdict, gap, and debt sources and must be labeled either a formal-version prerequisite or optional follow-up. Formal-version prerequisites are future conditions arising from W9's actual findings; optional follow-up is discretionary and must not be presented as required for a future project to start. Both forms are recommendations only, neither authorizes implementation, and neither settles an unresolved formal-version design question. The validator must reject placeholder, unsupported, or authorization-bearing recommendations.

---

## 10. Implementation lanes and path ownership

W9 implementation is small but must remain path-exclusive. Parallel lanes may write only their owned files; shared files are serialized through the integrator.

| lane | owned paths | responsibility | narrow verification |
|---|---|---|---|
| Lane A — inventory/pins | `v26/w9/inventory/**` or equivalent source-only modules; no upstream writes | enumerate all source artifacts, classify evidence, compute hashes, detect missing/unreadable artifacts | inventory unit smoke on fixture subset; no network |
| Lane B — evidence map/registers | `v26/w9/mapping/**` | build evidence map, failure register, open-gap registry, W3/W4/W6/W8 contradiction annotations, and source-backed actual W9 decision records | schema fixture validation; ensure every red run enumerated and P1–P5 decisions trace to evidence |
| Lane C — debt delta + handoff model | `v26/w9/debt/**`, `v26/w9/handoff/**` templates/code | generate D1–D5 implications, `decisions.json`/`next-steps.json` schemas, machine index references to both, handoff schema | JSON schema/round-trip validation; prerequisite coverage fixtures |
| Lane D — verdict drafting | `v26/w9/verdict/**`, new `v26/designs/feasibility-verdict-2026-12-08.md` | synthesize final document from machine map only after map complete; render `## W9 Decision Log` and `## Recommended Next Steps` from machine artifacts | no unsupported claim linter; category vocabulary and machine/human B1 parity checks |
| Lane E — validator/gate | `v26/w9/run_checks.py`, `v26/w9/validate/**`; optional diagnostic-only `v26/w9/.build/w9-dry-evidence/**` under `W9_DRY_RUN=1` | enforce document/evidence consistency, protected-input hashes, schema completeness, B1 presence/reference/non-authorization checks, forbidden claims; keep dry-run output non-authoritative and excluded from the per-path audit/staging | fixture-positive and fixture-negative validator tests, including dry-run path containment |
| Lane F — closeout | `v26/w9/README.md`, conformance/deviation rows, final handoff | only after gate green + independent review PASS; include decision-log and recommended-next-step references in README/closeout | per-path audit and final status; dry-run subtree excluded from staging |

If implemented by one agent rather than parallel workers, the lane order is A → B → C → E fixture validation → D → E authoritative gate → review → F.

---

## 11. Validator / authoritative gate contract

### 11.1 Decision: yes, a machine-checkable consistency gate is required

W9 has no runtime proof obligation, but because its output is an evidentiary adjudication consumed by a future project, a document/evidence consistency gate is required. It validates structure, references, hashes, completeness, controlled vocabulary, forbidden claims, and protected-input immutability. It does not re-run upstream runtime tests and does not certify production behavior.

### 11.2 Exactly one authoritative command

```bash
PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/w9/run_checks.py
```

- exit 0 + stdout/result `RESULT PASS` + token `pass_w9_feasibility_handoff_consistency_spike_only_not_production` means consistency gate green.
- exit nonzero or absent token means red/incomplete; no handoff, no closeout, no commit.
- No CLI arguments are authoritative. `W9_DRY_RUN=1` may write diagnostics only under the exact subtree `v26/w9/.build/w9-dry-evidence/**`. These diagnostics are non-authoritative: they are outside `v26/w9/evidence/<run-id>/`, must not be referenced by the master index, source pins, summary, artifact hashes, handoff, or verdict, and cannot contribute to a green result or emit the authoritative PASS token. The subtree is excluded from the per-path audit and commit staging; writing anywhere else remains forbidden.

### 11.3 Validator checks

The validator must fail closed on any violation:

1. **Schema completeness:** all JSON artifacts parse and satisfy required keys; no placeholder/TBD/empty required fields.
2. **Controlled vocabulary:** verdict categories, evidence classes, gap statuses, failure dispositions exactly match plan-controlled sets.
3. **P1–P5 completeness:** each proposition has category, positive/adversarial/counterevidence refs, proves/not-proves, residual risks, formal-version conditions, confidence.
4. **Positive+adversarial accounting:** if a proposition is `feasible_spike_only` or `conditionally_feasible_spike_only`, at least one positive and one actually executed adversarial reference must exist; otherwise verdict is invalid. `insufficient_evidence` must explicitly identify which side is missing/weak.
5. **Hash pins:** every referenced file exists, hash matches `source-pins.json`, and protected upstream artifacts equal pre-implementation protected-input hashes.
6. **Failure-register coverage:** all exact red/FAIL-reviewed run IDs listed in §6.2 are present, plus any additional runs discovered by inventory.
7. **Open-gap coverage:** exact carried gap IDs in §7.1 are present with correct non-closed statuses.
8. **No pass-by-citation:** no gap status may be `closed` solely because a later lane is green; closure requires exact evidence reference and is prohibited for carried gaps.
9. **Integration debt:** D1–D5 addendum exists, original questions preserved marker true, W7/W8 implications present, formal decisions enumerated, explicit not-decided statements present.
10. **Contradiction annotations:** W3 R01–R05, W3 handoff mismatch, W4 overlap substitution, W6 toolchain independence, W8 COMMIT-branch inspection result, offline-integration boundary all present.
11. **W8 branch inspection:** machine verdict must include `commit_in_flight_committed_branch_hit: true|false|indeterminate` with exact evidence refs; `true` requires case-level evidence, not inference.
12. **Forbidden-claim scan:** no artifact may claim production readiness/approval/release or use equivalent language except in explicit negation/non-authorization sections.
13. **Decision-log contract:** `decisions.json` exists and satisfies §9.3.1; the index references it; it contains actual source-backed W9 decisions with stable IDs, rationales, evidence references, and explicit non-authorizations. Require at least one verdict-adjudication entry for each P1–P5 and one debt-finalization entry for each D1–D5, plus actual evidence-weight/gap/scope decisions where applicable. Every reference resolves, categories match `verdict.json`, and deferred formal questions are not represented as decided. The §15 planning log and debt-delta question lists cannot satisfy this check.
14. **Recommended-next-step contract:** `next-steps.json` exists and satisfies §9.3.2; the index references it; each recommendation has resolvable exact source references, bounded rationale, and recommendation-only/non-authorization language. Every `formal_version_conditions` and D1–D5 `formal_version_decisions_required` item is covered by a `formal_version_prerequisite`; `optional_follow_up` items are distinct and cannot satisfy prerequisite coverage. Placeholder or unsupported recommendations fail.
15. **B1 machine/human/index parity:** the verdict MD contains `## W9 Decision Log` and `## Recommended Next Steps`; all machine IDs, statements, classifications, rationales, references, and non-authorizations are rendered without loss or contradiction. `index.json` contains `decision_log_ref`, `recommended_next_steps_ref`, and both human-document anchors/hashes; README links both deliverables. A link without rendered content fails.
16. **Supersession clarity:** new verdict cites historical 2026-12-05 verdict and states exact supersession relationship without deleting/rewriting it.
17. **Run scoping and dry-run containment:** all authoritative generated evidence is under exactly one `v26/w9/evidence/<run-id>/`; handoff only after green; run ID unique. Any `W9_DRY_RUN=1` output is confined to `v26/w9/.build/w9-dry-evidence/**`, is absent from all authoritative references/hashes, and cannot produce the authoritative PASS token.
18. **Per-path audit:** authoritative writes are limited to authorized paths; no W2–W8/integration upstream artifact modified. The diagnostic subtree `v26/w9/.build/w9-dry-evidence/**` is explicitly excluded from the audited path set and commit staging; its presence or absence cannot change gate status.
19. **Hash self-consistency:** summary contains hashes of all generated JSON artifacts, including `decisions.json` and `next-steps.json`, and the verdict MD after final write; validator recomputes them.

### 11.4 Evidence and handoff behavior

- Every authoritative validator run creates or updates only its own run-scoped evidence directory. An optional `W9_DRY_RUN=1` run may additionally create diagnostics only under `v26/w9/.build/w9-dry-evidence/**`; those diagnostics are not evidence and are excluded from summary/handoff references, per-path audit, and staging.
- `summary.json` contains counts for checks: pass/fail/missing/not-applicable using W1 vocabulary; missing required evidence is red.
- `handoff/<run-id>.json` is written only after green and must contain:
  - `status=gate_green_pending_independent_review`
  - `production_authorized=false`
  - `w9_release_created=false`
  - summary hash
   - `decisions.json` and `next-steps.json` paths/hashes plus verdict MD anchors for their human-readable sections
  - protected-input before/after hash manifest
  - explicit non-authorizations, including that neither recommendations nor decision-log entries authorize implementation
- Independent review occurs after gate green. Review PASS is required before closeout/commit.
- If independent review FAILs, fix only within scope and rerun the one authoritative gate; do not amend prior commit or rewrite upstream evidence.

---

## 12. Closeout, commit, and push discipline

After authoritative gate green and independent technical Review PASS:

### 12.1 Required closeout artifacts

1. Update `v26/w9/README.md` with final run ID, result, hashes, caveats, authoritative command, and links to `decisions.json`, `next-steps.json`, and their human-readable verdict sections.
2. Append/update a new W9 conformance matrix and W9 deviation ledger, including B1 artifact presence/parity and B2 dry-run exclusion results.
3. Append the integration-debt W9 finalization addendum if not already final.
4. Confirm the verdict MD contains the complete `## W9 Decision Log` and `## Recommended Next Steps`, and that the master index, summary hashes, and final handoff reference both machine artifacts and human anchors consistently.

### 12.2 Per-path audit

Perform a per-path audit: exactly the authorized authoritative paths changed; no upstream evidence/history modified; no secrets or scratch artifacts staged. The optional diagnostic subtree `v26/w9/.build/w9-dry-evidence/**` is outside the audited path set and must never appear in index, evidence, summary, handoff, or staging references.

### 12.3 Milestone commit and push

Create exactly one milestone commit using path-by-path `git add`; no `git add -A`, no amend, no force. Push `main` non-force per AGENTS.md.

### 12.4 Final exclusion and closeout checks

Before staging, verify that `v26/w9/.build/w9-dry-evidence/**` is excluded from the per-path audit and commit regardless of whether a dry run occurred, and that no dry-run diagnostic is treated as authoritative evidence. Verify that `decisions.json`, `next-steps.json`, the two human-readable verdict sections, their index references, and their summary/handoff hashes are all present and mutually consistent. Missing B1 artifacts or any authoritative reference to dry-run output blocks closeout.

If implementation is interrupted after gate green but before review/closeout, status remains `gate_green_pending_independent_review`, not milestone complete.

---

## 13. Implementation sequence

1. Lane A inventory: enumerate and hash all W2–W8/integration artifacts, including red runs and untracked/local evidence where present; classify availability but do not mutate it.
2. Lane B machine registers: construct evidence map, failure register, gap registry, contradiction annotations, and actual source-backed W9 decision records.
3. Lane C debt/index model: construct D1–D5 machine-readable delta, `decisions.json`/`next-steps.json` schemas, index references, prerequisite coverage, and handoff schema.
4. Lane E validator skeleton with fixture-negative tests before verdict drafting, so malformed verdicts, missing B1 artifacts, unsupported recommendations, and dry-run path escapes cannot pass.
5. Lane D verdict synthesis strictly from machine map. If evidence is ambiguous, use conditional/insufficient categories rather than overclaiming; render both required human-readable B1 sections from the machine artifacts.
6. Generate verdict document and machine artifacts, including the decision log and recommended next steps.
7. Run exactly one authoritative gate command. Red means stop/fix within scope; no partial closeout.
8. Independent technical Review of artifacts and verdict reasoning.
9. Closeout, per-path audit, single commit, non-force push.

---

## 14. Risks and mitigations

| risk | mitigation |
|---|---|
| Verdict overclaims production meaning | controlled vocabulary + forbidden-claim scan + explicit non-authorizations |
| W3 green given too much weight despite comparator defects | evidence class `C_contested`; exact W7 re-proof mapping; residual risk mandatory |
| W4 red history erased by final green | failure register enumerates all 16 red runs and requires closed-by-repair semantics |
| W4 literal overlap treated as proven | mandatory contradiction annotation and explicit adjudication of substitution |
| P4 language/toolchain ambiguity | separate subclaim fields for language surface vs toolchain independence |
| W8 COMMIT branch inferred rather than observed | machine field requiring exact evidence refs; indeterminate/not-hit is a limitation |
| Handoff consumers treat debt questions as answers | debt schema requires `explicitly_not_decided_in_v26` |
| W9 judgments or recommendations omitted from handoff | mandatory machine/human decision log and next-step artifacts, index references, prerequisite coverage, and validator parity checks |
| Recommendations mistaken for implementation authorization | classification plus explicit non-authorization on every entry and handoff-level denial |
| Dry-run output leaks into authority or staging | exact `v26/w9/.build/w9-dry-evidence/**` containment, authoritative-reference exclusion, and closeout audit exclusion |
| Document drift from machine artifacts | validator hashes generated docs/artifacts and checks cross-references |
| Protected upstream mutation | before/after protected-input hash manifest and per-path audit |
| Context Builder degradation causes missing source synthesis | disclose in provenance; compensate with exact source inventory and independent review |

---

## 15. Planning decision log

This section records planning-time decisions only. It is not the W9 implementation decision log and cannot satisfy §9.2/§9.3.1 or validator check 13; the required actual adjudication artifact is `v26/w9/evidence/<run-id>/decisions.json`, rendered in the verdict MD under `## W9 Decision Log`.

- D1: W9 is adjudication/handoff, not a new runtime proof lane — upstream evidence is fixed history.
- D2: The 2026-12-05 verdict is preserved as historical and superseded only by a new dated verdict document.
- D3: Context Builder/Oracle infrastructure is not used after two failures; this plan is a degraded direct-source Deep Plan and must disclose that provenance.
- D4: W3 gate-defect review is treated as a historical comparator limitation affecting evidentiary weight, not as standalone verdict authority, matching the owner baseline.
- D5: W9 requires a machine-checkable document/evidence consistency gate because the output is a machine-consumable adjudication package, even though no runtime gate is needed.
- D6: Exactly one authoritative command/token is defined; no alternate commands may certify completion.
- D7: W9 writes only new `v26/w9` artifacts plus the new verdict document and tightly controlled closeout/debt rows; all upstream evidence remains read-only.
- D8: Missing/substituted probes are limitations or insufficient evidence, never pass-by-citation.
- D9: W7 is classified as host-mediated composition evidence, not real host-import evidence.
- D10: W8 is classified as transaction-boundary crash evidence only; in-backend wasm executor crash semantics remain outside proven scope.
- D11: Integration debt finalization preserves questions and adds implications/decision requirements; it must not answer production design questions.
- D12: The final verdict may be negative, mixed, conditional, or insufficient-evidence; no outcome is predetermined by this plan.

---

## 16. Owner decisions / blockers

No genuine scope or authority blocker is currently identified. No owner decision is required before implementation beyond the already granted authorization. Automatic Orchestrate may proceed after independent technical Review of this plan, subject to the stop conditions above.

If implementation discovers that a verdict cannot be expressed without choosing a production design answer, that is a genuine scope blocker: stop and report rather than answering it inside W9.
