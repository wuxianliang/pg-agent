# v25 M0 baseline plan critique — 2026-11-07

## Scope and baseline

- Plan reviewed: `docs/plans/v25-m0-baseline-2026-11-07.md` (767 lines), cited below as `plan:<line>`.
- Export baseline reviewed **only** as requested: Lane 1 (`claude-opus-5-5`) at `prompt-exports/oracle-plan-2026-11-07-102054-m0-db4763-cbcc.md:366-885`, and Lane 2 (`gpt-6.1-sol-xhigh`) at `:887-1837`, cited as `export:<line>`. The composed prompt and `## Selection` were treated as context, not plan content.
- Focused source checks were limited to three seams: `v24/host/db.py`, `v24/host/journal.py`, and the named crash/recovery points in `v24/host/worker.py`. HEAD is `c1456908e3617a2e5382fbcb1bd681800269a9c3`.
- The five resolutions in plan §3.4 are accepted. Findings below do not reopen TypeScript bundling, clean-room oracle independence, M0 crash-probe scope, 13 workloads, or the J-encoded aggregate hash.
- Severity: **blocker** = can invalidate the baseline/evidence contract or make the stated work non-executable; **material** = must be corrected or decided for reliable implementation; **minor** = localized correction.

## Findings

### C-1 — `CapturingDB` names a nonexistent method and misses the actual transaction boundary

**Tag:** `code-disproven` · **Severity:** **blocker**

**Evidence.** Plan `:224` proposes five methods, `read/claim/settle/recover/command_recover`, and `:242` requires transaction facts and faithful domain-error capture. There is no `HostDB.command_recover`: the four public methods are `read` (`v24/host/db.py:123`), `claim` (`:174`), `settle` (`:184`), and `recover` (`:195`). All four delegate to `_call`, which alone owns cursor execution/fetch, `commit()`, exception-time `rollback()`, and final transaction-status enforcement (`:218-241`).

Method-only wrappers can record logical arguments and return values, but not the fixed SQL template, fetch behavior, actual commit/rollback event, rollback failure, or the precise point at which a driver exception leaves commit success unknown. Lane 1 selected `_call` as the choke point (`export:389`, `:558`); Lane 2 additionally required connection/cursor and commit/rollback observation (`export:1113-1115`). The plan dropped both physical-boundary designs.

**Precise correction.** Remove `command_recover` from the method list. Retain public-method wrappers for logical operations, and wrap `_call` (or the supplied connection/cursor proxies) for SQL/fetch/commit/rollback facts without issuing extra reader calls. Add commit-success, domain-error, execute-error, rollback-error, and lost-commit-receipt tapes; assert that the wrapper does not alter return values, exceptions, transaction status, or call counts.

### C-2 — The clock probe does not define which LOGIN may execute which statement

**Tag:** `under-specified` · **Severity:** **material**

**Evidence.** Plan `:434-444` and `:556-560` say to validate admin/scope-owner and service LOGINs and then attach `clock_timestamp()` to “each fixed reader.” The code deliberately separates those roles: control (admin or scope-owner) calls the nine readers and `command_recover`; service calls only `v24.advance` claim/settle (`v24/host/db.py:3-8`, `:30-57`). A literal all-roles × all-readers matrix either fails for an expected permission reason or requires an unauthorized privilege change.

**Precise correction.** Freeze a role-by-statement matrix before W7: admin and scope-owner execute every reader-plus-clock template; service exercises only its permitted synthetic claim/settle path plus session/IDLE checks. Expected service denial of readers is not the clock-probe no-go condition, and unexpected service success is an ACL failure. Keep the prohibition on `SET ROLE`, new RPCs, and privilege changes. Record the exact advance statement used for the service time sample rather than leaving it implicit.

### C-3 — The capture surface omits causal inputs, approval decisions, completion audit, and writer synchronization

**Tag:** `lane-loss` · **Severity:** **material**

**Evidence.** Plan `:220-249` names DB, journal, provider, process, and fair wrappers, but no worker-entry or dispatcher wrapper and no completion-audit artifact. Lane 2 required original worker arguments/default resolution/full stats or exception (`export:1110-1112`), dispatcher approval results (`:1117`), initial configuration/registry/journal bytes (`:1090-1097`), and final journal/ten-table/next-provider-request audit (`:1119`). Without these, a tape cannot consistently connect public-entry semantics → registry approval → process request → DB/journal postconditions.

The plan also assigns `seq` at event start across owner/offload threads (`:242-249`) but specifies no lock around sequence allocation and tape writes. Lane 2 explicitly required a write lock and prohibited external operations while holding it (`export:1143-1147`). Start-order sequence allocation alone does not make the counter or file writer thread-safe.

**Precise correction.** Add worker public-entry and dispatcher-approval observations, initial snapshots, and the named completion audit to `CaptureSession`. Specify one synchronization domain for sequence allocation plus evidence writes, with no external call under that lock. Preserve the existing rule that only captured send/transport runs on the offload thread. Add an interleaved-offload negative test proving unique start sequences, valid parent links, and intact JSONL records.

### C-4 — Raw evidence can bypass the proposed secret scan, and committed vectors lack a synthetic-only boundary

**Tag:** `lane-loss` + `absent-both` · **Severity:** **blocker**

**Evidence.** Plan `:207` reuses `_scan_secrets`, while `:225-227` captures actual journal bytes, provider bodies, environment values, stdin, and process results. The helper only walks dictionaries/lists/tuples/strings, matches a closed set of keys, and recognizes DSN/Bearer strings only at the beginning (`v24/host/journal.py:40-45`, `:87-104`). Production `append()` invokes it only on the structured `payload` (`:229`); it does not inspect arbitrary raw bytes, base64 payloads, process output, or inherited command logs. The plan does not define a pre-write binary scan.

Lane 1 required a `TapeWriter` that scans every line before writing (`export:557`). Lane 2 separately required committed vectors to come only from repository synthetic fixtures, with original captures kept private and public reviews excluding prompt/content/reasoning/token (`export:1299`). That public/private boundary is absent from the plan; “secret zero hit” alone does not establish it.

**Precise correction.** Define pre-write scanning for structured values **and raw bytes before base64 encoding**, including environment values, provider bodies, process streams, error strings, and inherited logs. Keep all original captures in private evidence; generate tracked `v25/vectors/**` only from named synthetic fixtures. State explicitly that public reports exclude secrets and prompt/content/reasoning/token. Apply Lane 2's common `format`/`v:1` and unknown-version failure rule to all new formats (`export:1044`). Add raw-byte DSN/Authorization leak negatives. A frozen vector may carry a content-hash-bound `python_trace_ref` to private evidence, but must not embed private raw bytes or rely on an unhashed mutable path.

### C-5 — Seed and environment semantics are insufficient to make repeatability falsifiable

**Tag:** `lane-loss` · **Severity:** **material**

**Evidence.** Plan `:203-205` strips environment variables but does not set `V24_UI_MODE=fake`, set `PYTHONHASHSEED`, or say how sanitized fixture configuration is re-injected. Its many seed requirements never define what a seed changes. Lane 1 assigned `random.Random(seed)` to scope/effect creation order and request-key naming (`export:600`). Lane 2 required per-process `PYTHONHASHSEED=<seed>` (`export:1564-1572`) and warned that `FakeJournal` set iteration cannot be assumed to have journal sequence order (`export:1005-1006`). Lane 2 also required both full enumerations for every seed (`export:1210`), which the plan's final 104/3,168 checks do not state unambiguously.

**Precise correction.** Define fixture generation, request-key naming, and creation order in terms of `random.Random(seed)`; set `PYTHONHASHSEED` before launching each capture/measurement subprocess; explicitly set fake UI mode and inject only the named fixture PG configuration after cleaning. Run and export both complete enumerations for each of 0/1/25, retaining a failure when set iteration causes genuine order divergence rather than sorting it into an ignore.

### C-6 — The clean-room fair model lost its algorithm, and runtime enumeration provenance was weakened

**Tag:** `lane-loss` · **Severity:** **material**

**Evidence.** This does not challenge the settled clean-room decision. Plan `:263-266` lists state fields and delegates the algorithm to the s12 README. Lane 2 supplied implementation-bearing rules now missing: consume one visit per RR scope; exclude effects already physically claimed in this call; enforce host burst 3 and the pre-claim guard; remove successful work but retain deferred work without reclaiming it in that call; classify idle/blocked after each complete pass from residual work plus actual progress; and return `budget_exhausted` rather than infer idle (`export:1186-1195`). Without those rules, two clean-room implementations can legitimately diverge.

The plan also emphasizes independent enumerators plus G11 stdout/count/digest checks. Lane 2 required invoking the original `model_check()` and `exhaustive_model(owner)` under wrappers, preserving their assertions, exporting original `model_enum` rows and full actual traces, and giving the new full-trace digest a distinct name (`export:1200-1210`). stdout was not to be the sole count proof. The plan's intended original-function invocation and separate new digest are not explicit.

**Precise correction.** Put the seven scheduling rules into `simulate_fair()`'s contract. Separately drive the original two enumeration functions externally, retain every original assertion, export old summary records unchanged plus full actual visits/claims/stats/final state, and name the new full-trace digest distinctly from legacy `trace_sha256`. Keep clean-room results, actual runtime results, counts, and set digests as separate fields; use stdout only as a secondary cross-check.

### C-7 — Normalization blurs scripted and real time, and no interface consumes `delta_rules.json`

**Tag:** `lane-loss` + `under-specified` · **Severity:** **material**

**Evidence.** Plan `:295-296` treats provider and process `wall_ms` alike and preserves “exact lease duration.” Lane 1 distinguished model `wall_ms` driven by a scripted clock—compare exactly—from process `wall_ms`, which is bounded-real and may be placeholder-normalized after validation (`export:573-575`). Lane 2 said **configured** lease duration (`export:1257`), not an exact sampled remaining-lease value. The current wording can hide a wrong scripted model duration while making real DB samples impossible to compare byte-for-byte.

Separately, `compare_captures(left, right)` at plan `:274` has no delta-rules input or named downstream application stage. Lane 1's comparator explicitly accepted delta rules (`export:576`). The plan never says how M2 applies the six exact allowed differences after building this M0 normalizer.

**Precise correction.** Require exact equality to the scripted model clock; reserve bounded-real normalization for process timings; preserve configured lease, causal ordering, and boundary classification rather than exact sampled remainders. Define a pure delta-application/comparison stage after integrity, identity, and digest validation and before the final J comparison product. Python-repeat comparison uses no deltas; M2 comparison may use only the six scenario-bound rules. An off-by-one scripted-clock negative and an allowed-field-outside-its-exact-position negative must fail.

### C-8 — The accepted crash-reachability probe lacks a mechanism that the code can actually provide

**Tag:** `lane-loss` + `code-constraint` · **Severity:** **blocker**

**Evidence.** Plan `:154`, `:337`, and `:545` require six READY/SIGKILL/new-PID probes but provide no child/barrier design. Lane 1 supplied the necessary seams: service-connection `BarrierConnection` proxies around commit, journal-append barriers where prepared hooks do not exist, and real OS SIGKILL rather than the existing `HostCrash` exception (`export:709-714`).

The source confirms why this cannot be improvised from `crash_after`: it raises `HostCrash` (`v24/host/worker.py:42`, `:150-151`), model has a `prepared` hook (`:1149-1150`), but tool and resource show only `started`/`finished` hooks (`:1246-1247`, `:1289-1290`, `:1313-1314`, `:1344-1345`). An exception test is not the required OS-crash evidence.

The plan's `2×2 × six windows × three seeds` matrix also never names the four cells, and drops Lane 1's `(1 + delta-trigger classes)` dimension (`export:709`). A `crash_alignment` reference alone does not prove those interactions are enumerated.

**Precise correction.** Without restoring full M2 orchestration, specify a minimal Python child and READY/go pipes, service commit-before/commit-receipt barriers, journal-append barriers for tool/resource prepared windows, SIGKILL, and restart under a fresh PID. Name the four cells explicitly as pre-crash writer → post-crash recoverer (`py→py`, `py→rs`, `rs→py`, `rs→rs`) and state which delta trigger classes expand each applicable cell. M0 executes only `py→py`, seed 0, exactly as DEV-M0-3 already rules.

### C-9 — Several delta contracts lost their decisive cases; D-RECOVER is internally contradictory

**Tag:** `lane-loss` + `contradiction` · **Severity:** **blocker**

**Evidence.** Plan `:95` correctly records that legacy Python increments `settled` merely after issuing recovery, but W6 says to “prove `settled` does not increase because a command was sent” (`:552`) without identifying this as the Rust expectation. Read as a Python expectation, it contradicts the established baseline.

Lane 2's delta matrix (`export:1216-1225`) lost the following implementation-bearing requirements in the plan:

- **D-TOKEN:** terminal same/different outcome, with zero old-outcome settlement and zero new IO.
- **D-NOIO:** adapter-absent, preflight/build failure, missing parent, and lease-insufficient triggers; only the three crash windows survived.
- **D-ERROR:** malformed adapter returns, availability/preservation of raw responses, dispatch-task panic/crash mapping, and DB/journal/invariant owner-stop cases; only build/send/interpret phases survived.
- **D-TOOLLEASE:** the normative `required = timeout_ms + 5000`, equality permitted, full preflight before a fresh immediately-pre-spawn sample, plus token replacement and stale-sample zero-spawn cases. The plan names `required±1` but never states the formula/equality or stale-token behavior.

Lane 1 also identified a necessary D-NOIO compatibility check: `_history` allegedly ignores no-IO finished records without assistant/tool messages, so the added record must not alter replayed provider history (`export:451`). That is a lane hypothesis to capture and test, not a fact to pre-write.

**Precise correction.** Split every delta into observed-Python and expected-Rust assertions; D-RECOVER must preserve the erroneous Python increment in the Python tape while prohibiting command-only increment in the Rust constraint. Restore the four groups above to named scenario IDs and postconditions. Add a D-NOIO next-history request-byte comparison and Python-restart compatibility case.

### C-10 — Measurement dropped per-RPC evidence and leaves the entry-mode sample matrix undefined

**Tag:** `lane-loss` + `question` · **Severity:** **material**

**Evidence.** The 13-workload ruling is accepted, but plan `:384-397` reports RPC counts only. Lane 1 also required per-RPC-name latency distributions including G wait (`export:592`) and canonical-JSON request/result logical byte counts, explicitly not network bytes (`:593`). Both are relevant to the stated RPC/G-lock baseline and do not introduce performance thresholds.

Lane 1 further required each workload to measure both the `run_once` loop and `run_scopes_until_idle` (`export:599`). The plan fixes acceptance at `13 × 3 × 35` (`:724`) without naming the entry mode for each workload or rejecting the dual-mode requirement. This changes the sample count and W10 implementation, not the already-settled workload count.

**Precise correction / decision needed.** Add per-RPC timing and logical-byte metrics with their exact canonicalization and setup/infrastructure separation. Before W10, either name one justified entry mode per workload or retain both modes and update the sample matrix/receipt accordingly; do not leave the runner to infer it from the workload name.

### C-11 — Canonical authority and several named vector edges were generalized away

**Tag:** `lane-loss` + `question` · **Severity:** **material**

**Evidence.** Plan `:71-80` freezes the Python `pg_jsonb_text` helper but does not require comparison with real PostgreSQL `jsonb::text`. Lane 2 explicitly required both outputs and a recorded applicability domain or blocker on divergence (`export:981`). Otherwise M0 can freeze a helper's approximation while naming it as the DB canonical contract.

The following Lane 1 cases were also reduced to generic coverage in plan `:538`:

- process stdin that is never read must not deadlock (`export:695`);
- provider `_safe_name` mapping, not just unnamed “mapping” (`:696`);
- concrete `lease_ms` anchors 1/120/239 seconds → 61/180/299 seconds, and pricing at named Asia/Shanghai peak/valley boundaries (`:696`).

These cases affect process lifecycle, request bytes, lease arithmetic, and pricing expectations; they are not decorative specificity.

**Precise correction / decision needed.** Generate paired helper/PostgreSQL canonical observations and decide before W4 which contract is authoritative if they differ; do not silently edit either expectation. Restore the named stdin, `_safe_name`, lease-anchor, and pricing-timezone vectors with stable error/output shapes.

### C-12 — The Cargo work item contradicts its own ruling and omits dependency-selection evidence

**Tag:** `contradiction` + `lane-loss` · **Severity:** **material**

**Evidence.** Q2 promises zero-dependency **and candidate-dependency** offline build probes (`plan:142`), but §4.9 and final acceptance require only a zero-dependency build plus metadata-derived cached labels (`:415`, `:722`). Lane 1 specified `generate-lockfile --offline`, `fetch --locked --offline`, and `build --offline --locked` in an external temporary probe, with resolution, build-script, transitive-dependency, and MSRV evidence (`export:760`). Lane 2 required package/version/features/MSRV/cache-path fields (`export:1495`). The plan retains neither the command sequence nor the complete record shape.

A minor scope contradiction also remains: §3.1 says “Rust code” is a non-goal (`plan:135`), while §4.9 requires `backends/rust.rs` (`:421`). The user's boundary prohibits Rust **production** code, not a non-production fixture.

**Precise correction / decision needed.** Before W8, either implement Q2's candidate probe in `mkdtemp` with the three offline stages and complete dependency metadata, or explicitly narrow Q2 to metadata-only and remove `rust_probe_lock.txt` claims that imply more. Keep the real workspace/Cargo.lock gate in M1a. Change §3.1 to “Rust production code and `v25/rust/`”; explicitly allow only the named test fixture.

### C-13 — No work item owns the private PG fixture/guard lifecycle required by three parallel workstreams

**Tag:** `absent-both` + `missing-dependency` · **Severity:** **blocker**

**Evidence.** W7 clock probes, W8 Unix-socket positive controls, and W10 measurement all require a live private PG/socket and fixture roles, yet their dependencies are respectively W0/W2, W0, and W3 (`plan:496-503`). No work item assigns creation, startup, socket/DSN distribution, serial ownership, teardown, or failed-setup cleanup. W10 additionally says it uses a local backend and guard-related evidence but does not depend on W8, which builds those facilities. Lane 2 explicitly made measurement depend on capture, guard, and fixture (`export:1641`) and made capture depend on the available guard (`:1733`).

Lane 1 explicitly required a private-PGDATA/sitecustomize bootstrap and nested-M4 verification (`export:775`); Lane 2 required an M4-style runner and separate fixture/guard dependencies (`:1560`, `:1641`). The plan reduces the bootstrap to risks rather than an owned interface. Lane 2's `probe_guard(...)` / `guarded_command(...)` contracts (`export:1461-1466`) also disappeared, leaving capture/measurement without an integration point.

**Precise correction.** Assign one W0/W1 fixture owner (not necessarily a new module) for private PGDATA, server/socket, database/roles, serial access, and reverse-order cleanup. Give `network_guard.py` explicit probe and guarded-command interfaces and make W7/W8/W10 depend on the fixture/guard pieces they consume. Specify the runner bootstrap and nested-M4 PGDATA behavior before scheduling inherited gates. Keep all DB users serial as the plan already requires.

### C-14 — Timeout and external-interrupt behavior has no process-tree or unknown-IO contract

**Tag:** `lane-loss` + `absent-both` · **Severity:** **material**

**Evidence.** `commands.json` has `timeout_s`, and the runner classifies timeout as exit 1 (`plan:362`, `:459`), but neither capture nor runner specifies admission closure, child-group termination/reaping, resource retention, or evidence finalization on SIGINT/SIGTERM/timeout. Lane 2 at least required stop-admission, bounded cleanup, incomplete evidence, and never reclassifying unknown external IO as unexecuted (`export:1626`). The detailed process-tree behavior is absent from both lanes.

**Precise correction.** Define one cancellation path for capture, measurement, and inherited commands: stop new dispatch/command admission; preserve the original outcome classification; bound any owner-side finish; terminate and reap the whole child process group on timeout; never roll back or replay an unknown external call merely to make cleanup convenient; retain resources whose close could destroy recovery evidence; and write an incomplete receipt with the interruption stage. Clean up only directories created and identity-checked by that run. Add scripted interruptions during provider send, backend execution, settle, and an inherited child gate.

### C-15 — Six PostgreSQL clients are unnecessary for proving a Unix-socket sandbox exception

**Tag:** `simpler-design` + `question` · **Severity:** **material**

**Evidence.** Plan `:409-411` requires each of six languages to prove a Unix-PG positive control. That silently adds a PostgreSQL wire/libpq and authentication dependency to every single-file offline fixture, although no such dependency is listed in W8 and backends are not supposed to receive DB credentials. Neither lane resolves this implementation contradiction; both repeat the requirement.

A private Unix-domain echo server is a sufficient and simpler positive control for the sandbox's per-language Unix-socket allowance. It tests exactly the L2 exception without implementing six PG clients. One separate host-side psycopg2 check can prove that the real private PG socket is usable.

**Precise correction / decision needed.** Use per-language loopback-denial plus Unix-echo-allowed probes, descendant-inheritance checks, and one real host-only PG positive control. If direct PG access by every language is genuinely a hard requirement instead of a sandbox-proof conflation, name the required client libraries, credentials, offline dependencies, and fixture ownership before W8; that answer materially changes the toolchain scope.

## Material questions to settle before implementation order is fixed

1. **Measurement entry modes (C-10, before W10):** one named mode per workload, or both modes as Lane 1 specified? The latter changes the fixed `13 × 3 × 35` acceptance matrix.
2. **Canonical mismatch authority (C-11, before W4):** if helper output differs from real `jsonb::text`, is the helper the scoped contract, is real PostgreSQL authoritative, or is M1 blocked pending a named revision?
3. **Candidate Cargo proof (C-12, before W8):** actual offline resolution/fetch/build as Q2 says, or metadata-only? This determines whether `rust_probe_lock.txt` and W8's estimates are meaningful.
4. **Meaning of the six-language Unix positive control (C-15, before W8):** Unix-socket capability, recommended here, or six authenticated PostgreSQL clients? These have fundamentally different dependencies and backend trust implications.

## Verification limits

This was a document and named-source review only. No database, gate, provider, network, build, or crash probe was run, and no `v24` or plan content was modified. The only new artifact is this critique.
