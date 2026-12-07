# v26 Offline Integration Observation Spike Plan — Independent Design Critique

日期： 2026-12-07
对象： `docs/plans/v26-integration-observation-spike-plan-2026-12-07.md`
 verdict：**FAIL**

## Context and scope

This is one bounded, source-backed design critique, not an implementation review and not an Oracle adjudication. The prescribed Context Builder plan route failed before analysis, so no generated planning export or model verdict was used. C1/C4/P1 production semantics remain owner-gated.

The investigation baseline was verified directly:

```text
SHA-256(docs/investigations/v26-integration-seams-2026-12-07.md)
= 1c907e85deb5580a8e3fd8c5bcec57333c9c3fe75a9e052efe2f0eba7f83b3f1
```

The review covered only the plan, that investigation, and load-bearing W6/contract/gate/closeout sources. A scoped `git diff` showed no current-source changes from W6 baseline commit `4d42297f9bf4d08de0f695554635291e278a38bf` in `v26/w6` or the shared runtime config. No gate, provider, network, PostgreSQL, DuckDB, dependency installation, or implementation command was run.

The verdict is **FAIL** because findings 1–3 leave the prescribed gate/closeout architecture without an implementable path as written, and finding 4 omits a locally reachable lifecycle requirement. Findings 5–6 must also be resolved before freezing the executable matrix.

## Ranked findings

### 1. BLOCKER — The fixed `O_EXCL` handoff makes the required fresh-green workflow fail on the second green run

**Sources**

- Every evidence/handoff write is non-overwriting, non-truncating, and non-unlinking; the green handoff is one fixed path, `v26/integration/handoff/observation-to-owner.json` (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:396-400`).
- Review starts after the **first green run**; actionable findings require fixes and a fresh full gate, followed by a final green closeout (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:472-488`).

**Problem**

The first green run creates the fixed handoff with `O_EXCL`. Any later green run must create that same path again while being forbidden to overwrite or unlink it. Thus the explicitly required recovery path for a review finding—fix, rerun green, reconcile the new run—cannot succeed. Even without a code finding, the wording around a separate “final green run” is ambiguous about which run the independent review actually approved.

This is not merely a documentation nuance: it determines whether WI-4/WI-5 can ever close after a normal review iteration.

**Required correction**

Choose and test one coherent lifecycle before implementing the writer:

1. Prefer run-scoped handoffs such as `handoff/<run-id>.json`, all immutable, with closeout naming exactly the reviewed final run; or
2. Defer creation of the single fixed handoff until the selected final green candidate, with a separate non-handoff review-input mechanism for earlier runs.

Also freeze the ordering as **fresh final gate → independent review of that exact source/run → closeout**. If source changes after review, require both a new gate and a new review of the new run. Add a writer test with two successive green runs; both evidence sets must remain intact and only the explicitly selected run may close out.

### 2. HIGH — One `HostRuntime` per run is incompatible with the only specified one-request CLI topology

**Sources**

- The plan requires one `HostRuntime` per authoritative run so all calls share Engine coordinates (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:202`).
- Python is the authoritative matrix/evidence coordinator, while the only listed adapter binary accepts one request file and emits one response (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:86`, `:370`, `:414`).
- Each `HostRuntime::new` constructs a new Engine and process/start identity (`v26/w6/host/src/runtime.rs:43-44`, `:62-85`). W6 treats same-Engine accounting as an explicit control, not an incidental property (`docs/reviews/v26-w6-conformance-matrix-2026-12-06.md:107-118`).

**Problem**

If Python invokes the specified CLI once per matrix case, every invocation is a new process with a new `HostRuntime`, Engine ID, PID/start token, and engine counter. That violates the run-wide Engine invariant. No batch binary, persistent stdin/stdout protocol, or single Rust matrix invocation is listed. Conversely, if the intent is for one Rust test/process to execute the matrix, the interface by which Python submits cases and receives structured responses is unspecified. The matrix also lacks an explicit same-Engine assertion equivalent to W6’s control.

**Required correction**

Resolve this before WI-1/WI-2 because it changes the public library and runner interfaces. The smallest design that preserves the stated verification is:

- retain the one-request CLI for non-authoritative probes;
- add one integration-internal **batch library entrypoint or batch binary**, invoked once per authoritative run;
- construct one `HostRuntime` in that process, then perform fresh preflight and fresh Store/Instance per attempt;
- return all case responses to the Python evidence coordinator;
- assert one runtime identity across all cases, distinct Store/Instance IDs where required, and the intended engine-new count.

A per-request-process design is simpler, but it must explicitly remove the run-wide Engine claim and justify the weaker verification; it cannot silently keep the current wording.

### 3. HIGH — Required fixture mutations and fault injections have no lawful authoritative execution seam

**Sources**

- Registry paths may resolve only to declared W6 locations or `v26/integration/fixtures/**` (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:162`).
- Load negatives require integration-run copies for substitutions (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:320`), while run-local mutated inputs are placed under `evidence/<run-id>/fixtures/**` (`:390`).
- L01/L02/L12/L13 require alternate registry/identity/expected-ABI/missing-file conditions (`:324-337`). B04/B06/B10/B11 require injected durations, limiter denial, and host faults (`:346-353`).
- The closed request has no injection field, and the only listed execution interfaces are generic library “test seams” and the one-request CLI (`:410-414`).

**Problem**

A run-local registry entry pointing at the prescribed evidence mutation directory violates the registry’s own allowed-root rule. A fixed committed registry also cannot select different per-case substitutions that deliberately retain the same artifact coordinates without either duplicate digest entries or a case-specific override. The plan does not define an alternate-registry argument, a trusted fixture-override object, or a harness-only execution configuration.

The same gap affects deterministic budget/host cases: clock/duration/limiter/fuel-accounting injection cannot be represented in the closed request. Naming Rust test seams does not specify how the no-argument Python gate turns those tests into the required request/response case records and expanded inventory. Testing an internal helper alone would not prove the adapter’s stage ordering and response classification.

**Required correction**

Define a trusted, harness-only execution configuration distinct from the closed request, and route every required matrix case through the same adapter state machine. A single batch entrypoint from finding 2 is a natural carrier. It should bind each case to:

- the immutable base registry entry;
- explicit run-scoped fixture overrides and their before/after hashes;
- typed clock/duration/limiter/host-fault injection points;
- an evidence marker proving that injection was harness-only.

If evidence-relative overrides are retained, add that exact run root to the path policy and enforce no symlink escape with anchored/no-follow resolution. Otherwise, use precommitted immutable mutation fixtures under `v26/integration/fixtures/**` and specify how alternate malformed registries are selected. Do not add injection keys to the production-shaped request or expose a raw execution mode.

### 4. HIGH — Semantic freshness coverage omits the plan’s own post-call `host_error` branch

**Sources**

- The audited investigation requires fresh mutable state after success, business error, trap, **host/SQL error**, cancellation, abort, or crash (`docs/investigations/v26-integration-seams-2026-12-07.md:48-58`).
- The adapter explicitly permits `host_error` after a guest call, retaining the raw outcome; fuel-accounting failure after a call is one such case (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:196`, `:239`).
- Freshness sequences cover ok, guest error, trap, and post-entry local budget only (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:257-258`, `:296`).

**Problem**

A post-call `host_error` is locally reachable after the freshness body has mutated its global and linear-memory sentinel. It is therefore a distinct early-exit branch for which the next attempt must still construct clean state. Omitting it weakens the investigation’s lifecycle requirement precisely where adapter-specific error handling can bypass common cleanup/projection logic. Production host/SQL/cancel semantics need not be simulated to test this local branch.

**Required correction**

Add a freshness sequence in which attempt 1 mutates, returns raw `Ok`, and is converted to `host_error` by a typed post-call accounting/serialization fault; attempt 2 uses a sufficient output budget and must return the byte-identical initial-state output with fresh Store/Instance IDs. Add the corresponding known-reuse control. Keep cancellation/FATAL/abort and real host/SQL behavior explicitly unclaimed and owner-gated.

### 5. MEDIUM — P06 freezes a guest-call zero-fuel stage without establishing that C17 instantiation consumes no fuel

**Sources**

- The plan says the selected positive fixture with zero fuel “reaches the call” and deterministically returns `local_budget/fuel_limit`, while allowing other fixtures to exhaust at `instance_create` (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:226`; P06 at `:291`).
- W6 installs fuel **before** `linker.instantiate` (`v26/w6/host/src/runtime.rs:601-618`). Its existing execution path has only the fixed 500,000,000-fuel control (`v26/w6/host/src/runtime.rs:14`, `:612`), not a zero-fuel stage proof.
- The C17 glue exports an initialization routine (`v26/w6/bodies/c17/glue.c:124-126`).

**Problem**

The local choice “accepted admission, then out-of-fuel” is allowed by the investigation, but the stronger claim about the exact lifecycle stage is not established by the cited source. Fuel is available for consumption before the typed call, and the plan itself acknowledges instantiation-time exhaustion as a possibility. If the selected component consumes fuel during startup, P06’s required `guest_call_attempted=true`/call-stage expectation will be red even though typed out-of-fuel classification is correct.

**Required correction**

Before freezing P06, use a bounded non-authoritative API probe or existing artifact metadata to establish the selected component’s startup fuel behavior. Then either:

- require the exact observed stage with typed `Trap::OutOfFuel` and matching lifecycle flags; or
- explicitly allow `instance_create` versus `guest_call` as separate expected local-budget cases, without inferring either from error strings.

Do not weaken the requirement that zero is neither unlimited nor malformed, and do not turn this local classification into a C4 production decision.

### 6. MEDIUM — The authoritative matrix omits several closedness, CLI, and append-only failure paths that the plan itself defines

**Sources**

- Malformed/unreadable input is exit 2, and host integrity failure before a response is exit 3 (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:149`, `:198`). “Every parseable request yields” a response at `:168` needs that initialization qualification.
- Duplicate registry digests and absolute/`..`/symlink-escape paths must fail closed (`:162`), but §9 has no executable case for these conditions.
- Evidence is a multi-file append-only inventory with secret scanning and a green handoff (`:382-400`). W6 explicitly left crash-time summary/harness-error hardening open (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:25-29`), but the integration plan neither specifies nor registers an equivalent limitation.

**Problem**

The matrix can go green without exercising the only documented nonzero CLI branches or the registry’s principal path-exclusivity rules. Duplicate JSON member handling is also unstated in both baseline documents; a closed envelope should reject duplicates rather than depend on a parser’s last-value behavior.

For evidence, a crash between `observations.jsonl`, the per-case file, summary, harness log, handoff, and final token can leave partial artifacts. Exact reconciliation prevents a normal PASS, but the plan does not define the required incomplete-run behavior or prove that a later run never reuses those paths. Secret scanning likewise needs to happen **before** each immutable write; detecting a secret afterward cannot be remedied by redaction under the no-overwrite/no-unlink rule.

**Required correction**

Add explicit cases or focused gate-owned tests for:

- malformed JSON, invalid UTF-8/unreadable request, duplicate top-level/nested members, and exit 2 with no structured response;
- injected pre-response runtime/manifest initialization failure and exit 3;
- duplicate registry digest, absolute path, `..`, and symlink escape, each with a frozen plane/stage classification;
- writer faults between observation/case/summary/handoff/final-token steps, requiring nonzero/non-PASS, no reusable run ID, no unauthorized closeout, and byte-identical preserved prior evidence;
- in-memory secret scanning before every `O_EXCL` write.

If full crash-time summary hardening is intentionally out of scope, register that exact limitation as an integration open gap rather than implying crash-complete evidence. The simpler empty-output/zero-output-limit rule can be covered by a unit test of the post-call cap with an empty byte vector; no new guest fixture is necessary.

## Material implementation-order questions

1. **Before WI-1/WI-2:** Is same-Engine execution across the entire authoritative matrix required? If yes, the single-process batch interface must precede serde/CLI and evidence-schema finalization (finding 2).
2. **Before Lane B/Lane C ownership freezes:** Are mutations committed immutable fixtures or run-scoped overrides, and what trusted batch configuration carries them and deterministic faults? This determines registry validation, path roots, and case-record provenance (finding 3).
3. **Before WI-4 writer implementation:** Are handoffs run-scoped, and which exact run is independently reviewed after any fix? This determines whether repeated green runs are possible (finding 1).
4. **Before freezing §9:** Is post-call `host_error` freshness required now, and what exact stage is required for zero fuel? Both answers change fixture sequences and expected lifecycle assertions (findings 4–5).

## Verified details that should be retained

The following load-bearing claims were spot-checked and are accurate; this critique does not recommend deleting them:

- W6 publicly exposes `HostRuntime.engine`, `PreparedLoad.component`, `preflight_component`, and `invoke_prepared`; the expected-ABI helper has the stated public signature (`v26/w6/host/src/runtime.rs:43-44`, `:132-143`, `:200`, `:586`; `v26/w6/host/src/cli_support.rs:148-178`).
- W6’s identity → byte parse → core inspect → decode/deserialize → surface → descriptor order, including same-Engine fresh precompile and supplied/fresh cwasm binding before unsafe deserialization, matches the plan (`v26/w6/host/src/runtime.rs:200-481`).
- The existing C17 glue returns `16 + input_len` bytes and handles empty input as `guest_err` before entering the body; the 496-byte input/512-byte output probe is therefore valid (`v26/w6/bodies/c17/glue.c:100-116`; `v26/w6/host/tests/w6_host_tests.rs:157-201`).
- The logical budget has exactly 13 required fields, with zero meaning no resource and meet narrowing (`v26/contracts/schema/logical-schemas-v2.md:146-190`).
- The exact `W6-MISS-02..09` propagation and non-production/non-receipt/non-cancellation boundaries agree with the W6 ledger and investigation. No finding here authorizes closing those gaps or changing C1/C4/P1 semantics.

## Verdict

**FAIL.** Do not start the planned lane split or freeze the executable matrix until findings 1–4 have source-level resolutions and findings 5–6 have explicit expected cases. The W6 reuse strategy itself remains sound; the blocking defects are in run topology, mutation/injection plumbing, lifecycle coverage, and immutable closeout sequencing—not in the accurate W6 detail or the offline non-production boundary.
