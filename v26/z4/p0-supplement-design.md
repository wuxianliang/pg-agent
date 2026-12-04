# v26-Z4 P0 supplement — pre-registered design for epoch+fuel concurrency and signal/mask hardening

日期：2026-12-05 · 状态：**pre-registered design only; no supplement experiment has run** · 授权范围：owner 已授权提前准备/启动两个补证 evidence gates：（a）overlapping concurrent backends with `epoch_interruption=true` and `consume_fuel=true` both enabled；（b）signal/mask hardening。本文只冻结设计与执行核对面，不是实验结果、不是生产实现、不是生产启用批准。

权威输入：`v26/z4/experiment-design.md`、`v26/z4/case-registry.json`、`v26/designs/epoch-interrupt-decision-v1.md`、`docs/reviews/v26-z4-epoch-interrupt-spike-conformance-matrix-2026-12-04.md`、`docs/reviews/v26-z4-epoch-interrupt-spike-deviation-ledger-2026-12-04.md`。本文引用但不修改原 Z4 README/reviews/evidence/case registry。

## 1. Scope and non-goals

### 1.1 In scope

1. A spike-only supplement matrix that fills exactly two open evidence holes:
   - DEV-Z4-7: no dedicated repeated matrix for overlapping concurrent PostgreSQL backends when epoch and fuel are both enabled;
   - DEV-Z4-10: current ticker only proves an in-closure `pthread_sigmask` call succeeded and leaves the spawn-to-mask window open.
2. Runner/probe reporting corrections and instrumentation strictly necessary to make those two gates mechanically auditable.
3. Evidence capture in the locked Z4 spike environment: macOS arm64, copied scratch PostgreSQL 18.4, Rust/cargo 1.96.0, pgrx/cargo-pgrx 0.19.1, wasmtime crate exactly 44.0.0, wasm-tools 1.263.0, panic profile `unwind`, Cranelift, component model, effective async false, effective parallel compilation false.
4. The fixed process-wide trap policy remains exactly `macos_use_mach_ports=false`, `signals_based_traps=false`. Mixed trap policies remain forbidden. `panic=abort` remains forbidden.

### 1.2 Non-goals / hard exclusions

- Not production `pgagent_wasm` implementation and not production enablement.
- Not a C4 budget implementation, not a Z1b contract upgrade, and not a production SQLSTATE/error-contract decision.
- Not an external executor design or validation. Nothing here creates termination/fence evidence or unknown-outcome semantics for hard wall-clock execution.
- Not nested execution, not guest→host→guest reentry, and not in-backend threaded worker fibers. Those remain closed in P0; the single backend-local epoch ticker under test is not a worker fiber and does not execute guest or PostgreSQL work.
- Not a ticker panic/heartbeat-loss/join-pathology/long-run-soak/performance-load matrix except for the narrow spawn/handshake/mask failure-injection rows explicitly registered below; the concurrency rows are functional overlap evidence, not performance or soak approval.
- Not tight-loop `statement_timeout`, `pg_terminate_backend`, SIGTERM, SIGQUIT, fast-shutdown, or postmaster termination-path coverage; those remain DEV-Z4-9 downstream work.
- Not Linux, release-profile, or production-platform evidence. macOS arm64 non-release spike-profile results must not be extrapolated.
- Not approval of the probe-only `before_shmem_exit`+JSONL channel as a production hook.
- Not permission to modify the frozen finite/spin component artifacts, WAT/WIT, input semantics, toolchain, tick interval, trap policy, or fuel formula during execution.

## 2. Prerequisites before any formal supplement execution

Formal execution is prohibited until every item in this section is complete. Development smoke tests may occur only as non-formal evidence and must not be cited as supplement matrix rows.

### 2.1 Corrected-runner hazards registered by independent review

Current line references are for the 2026-12-05 working tree and may shift when fixed.

| ID | current defect | required correction before formal execution | required verification | rerun consequence |
|---|---|---|---|---|
| PROC-Z4-11 | `CaseContext.finish` computes `result["artifact_hashes"]` before writing `artifacts/harness-evidence.json` (`matrix_runner.py` currently lines 528-530), and `execute_case` later rewrites that file after adding completion evidence (currently line 1524). Thus the result hash set omits or cannot authenticate the final harness evidence. | Make the write order exactly: collect case facts → append the final case-completion event → write final `artifacts/harness-evidence.json` atomically → enumerate artifacts and compute `artifact_hashes` → write `result.json` atomically → write `summary.md` → update supplement registry/update log. `result.json` and `summary.md` remain excluded from their own hash set. Every file under the case directory other than those two must be represented, including final `artifacts/harness-evidence.json`. | For every formal result, a mechanical post-run validator recomputes the SHA-256 of every listed file and requires equality; it also requires `artifacts/harness-evidence.json` to be present in `artifact_hashes`. A missing/extra unaccounted file is a harness failure. | No rewrite of old Z4 evidence. No fresh original 39-case matrix is required merely to correct this reporting defect. The supplement matrix itself must be a fresh supplement matrix using the fixed ordering. |
| PROC-Z4-12 | manual-control reporting reads `fact.get("elapsed_ms")` while `AsyncStatement.fact()` emits `duration_ms` (`matrix_runner.py` currently lines 456 and 956). | Change the manual-control report source to `duration_ms` and add a regression fixture proving that a fact containing `duration_ms` is copied into `window_facts.duration_ms` without renaming or loss. | Pure fixture/unit-level verification is sufficient for the supplement because no supplement predicate consumes `CTRL-EPOCH-MANUAL` duration. If a future gate uses manual-control duration as load-bearing evidence, that future gate must run at least a targeted corrected `CTRL-EPOCH-MANUAL`; a full 39-case rerun is not required solely for PROC-Z4-12. | Same as above: correction does not invalidate or require repetition of the original matrix by itself. |
| PROC-Z4-13 | matrix process exit status currently becomes nonzero only for `not-executed/missing` (`matrix_runner.py` currently lines 1627-1631), so ordinary `fail` rows can still exit 0. | Implement exact supplement exit semantics: `0` only when all executed rows are `pass` or explicitly pre-waived `not-applicable`; `1` if any `fail` and no missing; `2` if any `not-executed/missing` and no fail; `3` if both fail and missing; `4` for runner/usage infrastructure failure before case execution. For counts/exit status, a registered mandatory row with no valid finalized current-run result counts as `not-executed/missing`, but the runner must not fabricate a per-case `result.json` for it. Machine counts and per-row result validation remain mandatory even when exit is nonzero as expected. | Pure state-matrix fixtures for pass/fail/missing combinations plus a post-run count validator. No fake candidate result may be written into the formal registry solely to test exit status. | Exit-status correction alone does not require a fresh original full matrix. The existing final exit-0 fact remains only a completion fact for the already-reviewed `pass=38`, `not-applicable=1`, `fail=0`, `not-executed/missing=0` matrix. |

**Precise full-matrix answer:** fixing PROC-Z4-11/12/13 requires **neither** a fresh original 39-case matrix **nor** retroactive mutation of old evidence before these two supplements may run. The independent-review disposition already says the narrow final Z4 pass may be maintained with caveats and no mandatory full repetition. The required fresh matrix here is the **complete supplement matrix** defined in this document, run once under a single supplement run id with the corrected runner and the final frozen probe binary. The §2.3 probe instrumentation and Option H implementation do change the exact probe dylib; therefore old 39-case evidence must not be represented as evidence for that new binary. That fact still does not make a fresh original 39-case matrix a precondition for this supplement: the supplement is the authorized new evidence matrix for the new binary. If a later owner/gate wants the original 39 narrow semantics reasserted for the changed binary, that is a separate explicit targeted/full-matrix decision. Separately, future production transfer/release/platform/profile/probe implementation changes may independently require a fresh Z4-equivalent load-bearing matrix under DEV-Z4-14/20/23; that downstream requirement is not a prerequisite for executing this supplement and is not authorized by this document.

### 2.2 Runner execution/reporting prerequisites in addition to PROC-Z4-11/12/13

1. Create a separate machine registry at implementation time: `v26/z4/p0-supplement-case-registry.json`. It must contain exactly the cases, order, state vocabulary, evidence paths, repeat counts, predicates, and result semantics in this document. **Do not mutate `v26/z4/case-registry.json`.** The supplement runner may import corrected shared primitives from `matrix_runner.py`, but registry ownership, case order, evidence root, and exit behavior are supplement-specific.
2. Formal command must be exactly:

   ```bash
   uv run --frozen python v26/z4/p0_supplement_runner.py --matrix
   ```

3. Use a separate evidence root and run-id format `p0sup-YYYYmmddTHHMMSSZ` in UTC:
   - cases: `v26/z4/evidence/p0-supplement/cases/<lowercase-case-id>/`;
   - top-level command artifacts: `v26/z4/evidence/p0-supplement/matrix-command-log.json`, `matrix-summary.json`, `matrix-updates.jsonl`, `case-registry-before-<run-id>.json`;
   - archives: `v26/z4/evidence/p0-supplement/archive/<run-id>/`.
4. Before each run, copy the supplement registry as backup. Before each case, move any pre-existing case directory into the run archive. Before writing top-level artifacts, archive pre-existing top-level artifacts. Never silently overwrite or commingle rows. Do not archive or mutate original `v26/z4/evidence/cases/`; those are out of scope.
5. A formal closeout matrix must have one run id for all supplement rows. If a harness infrastructure defect prevents completion, stop, preserve/archive the partial run, fix the defect, and rerun the **whole supplement matrix** under a new run id. Do not patch individual formal rows after debugging. Candidate-valid `fail` evidence is never retried into silence.
6. Concurrent rows must use an explicit setup-ready barrier: all target connections must complete configuration, optional warm initialization, and pid capture before the release gate opens. Releasing on pid-only readiness is insufficient.
7. Each concurrent backend row must record client-side statement start/end timestamps, backend pid, backend boot, engine id, ticker id/thread id, per-store deadline ticks, exact fuel budget, boundary receipt, SQLSTATE, error text hash/preview, and followup results.
8. The runner must classify harness/infrastructure failure as `not-executed/missing`, not as `not-applicable` and not as candidate failure. Physical candidate behavior that violates a pre-written predicate is `fail` evidence.
9. After each `result.json` is finalized, append exactly one `matrix-updates.jsonl` record containing case id, run id, state, result path, `result.json` SHA-256/byte count, and final `artifacts/harness-evidence.json` SHA-256/byte count. The log is append-only within a run; never rewrite earlier lines to hide a failure.
10. Supplement registry state writes must be atomic whole-file writes after the append succeeds. A partially written registry, missing append record, or result without registry state is matrix infrastructure failure.

### 2.3 Probe/reporting instrumentation prerequisites

The existing boundary receipt and ticker facts are insufficient for these supplement rows. Before formal execution, the probe must expose at least the following probe-only facts. These instrumentation changes are part of the spike probe, not production code. Frozen schema names are: boundary receipt `v26-z4-boundary-receipt-v2`; ticker startup/mask facts `v26-z4-ticker-startup-v1`; direct-spawn probe output `v26-z4-sm-direct-probe-v1`; static audit output `v26-z4-sm-static-audit-v1`. Do not silently extend `v26-z4-boundary-receipt-v1`.

1. **Store arming/attribution facts** for every spin/finite typed call, using exactly these key names:
   - `store_armed_unix_ns`/`store_armed_monotonic_ns`, `typed_call_start_unix_ns`/`typed_call_start_monotonic_ns`, and `typed_call_end_unix_ns`/`typed_call_end_monotonic_ns`;
   - `trap_observed_unix_ns`/`trap_observed_monotonic_ns` whenever a typed trap/error is observed, plus `cancel_observed_unix_ns`/`cancel_observed_monotonic_ns` whenever cancellation state is checked;
   - `epoch_deadline_ticks` as passed to the Store;
   - `fuel_budget_units`, `fuel_before`, and `fuel_remaining`;
   - `ticker_ticks_at_arm` and `ticker_ticks_at_trap` when available;
   - derived `ticks_advanced_while_armed` when both tick observations exist;
   - `typed_trap`, `trap_stage`, `root_cause_is_trap`, `sqlstate`, `class_tag`, and `guest_output_after_interruption`.
2. **Hardened ticker startup facts**:
   - caller signal-mask snapshot immediately before pre-mask and immediately after restore;
   - pre-mask rc, spawn rc/error, restore rc;
   - ticker closure-entry mask snapshot taken before any explicit mask mutation;
   - `entry_mask_all_maskable_blocked` boolean;
   - handshake complete/timeout/mismatch outcome and timestamps;
   - activation accepted/rejected decision;
   - final ticker mask snapshot before thread exit;
   - stop request, join begin/end, join error, join latency, tick count.
3. **Probe-only failure-injection facts** identifying the exact injection mode (`none`, `spawn_error_after_premask`, `handshake_timeout`, `entry_mask_mismatch`, `legacy_self_mask`, `legacy_widened_window`) and confirming that injection is feature-gated and scratch-armed.
4. **Binary/config freeze facts**: SHA-256 of the exact probe dylib, SQL/control files, runner source, ticker source, supplement registry, finite component, and spin component. All formal rows in one matrix must use the same probe dylib hash. Do not rebuild midway through a formal run.

## 3. Common supplement evidence contract

### 3.1 State and interpretation vocabulary

Machine states remain exactly `pass`, `fail`, `not-applicable`, `not-executed/missing`. No supplement row has a pre-approved `not-applicable`; any use requires owner/coordinator written waiver before execution. Capture-only `pass` means only complete capture/classification, never safety.

### 3.2 Boundary attribution rules

For non-cancel rows:

- **epoch-attributed** requires all of: `typed_trap="Interrupt"`, `fuel_remaining` present and `>0`, SQLSTATE `53000`, class tag `budget_exhausted_epoch`, typed call returned error, and no guest continuation/output.
- **fuel-attributed** requires all of: `typed_trap="OutOfFuel"`, `fuel_remaining=0`, SQLSTATE `53000`, class tag `budget_exhausted_fuel`, typed call returned error, and no guest continuation/output.
- Any missing trap variant, missing fuel fact, zero-fuel-plus-Interrupt ambiguity, mismatched class tag, ordinary guest/business-error classification, or guest output after interruption is a classification/behavioral failure, not an attribution miss.

For cancel rows:

- epoch interaction requires SQLSTATE `57014`, class tag `cancel_with_epoch_interruption`, `typed_trap="Interrupt"`, fuel remaining present and `>0`, cancel request before backend trap/cancel observation, and a complete joint receipt;
- fuel interaction requires SQLSTATE `57014`, class tag `cancel_with_fuel_interruption`, `typed_trap="OutOfFuel"`, `fuel_remaining=0`, cancel request before backend trap/cancel observation, and a complete joint receipt.

### 3.3 Overlap proof for concurrent rows

A round is overlap-proven only if both are true:

1. the case-defined backend operation intervals have a nonempty intersection: `max(operation_start_ns) < min(operation_end_ns)` across all target backends in the round; and
2. client-side target statement start spread satisfies `max(statement_started_ns)-min(statement_started_ns) <= 100 ms`.

For EF spin rows, the operation interval is the probe-reported typed guest call interval `[typed_call_start_unix_ns, typed_call_end_unix_ns]`; client SQL statement timestamps alone are insufficient because cold compilation/runtime initialization may consume part of the statement. For SM direct-spawn rows, the operation interval is the probe-reported direct-probe active interval `[probe_entered_unix_ns, first_interrupt_checkpoint_unix_ns]`. Client statement start spread may use the harness monotonic clock because all starts are issued by one Python process; backend operation intersection must use Unix epoch nanoseconds.

Failure to prove overlap is not by itself candidate failure; it makes the round invalid for repeat-count purposes. If overlap is proven and behavior violates a predicate, that is candidate-valid `fail` evidence.

### 3.4 Repeat-count aggregation for repeated predicate rows

For each case, execute exactly the pre-registered number of attempts. A valid round must satisfy its case-specific interaction/attribution/probe rule. This aggregation applies to every repeated predicate row. When a case table gives `attempts → required valid rounds`, use that minimum; otherwise every registered repetition must be valid and pass. Aggregation is mechanical:

1. if any executed round contains a behavioral/classification/cross-interference/join/residue/crash/hang/hard-cap violation, the case state is `fail`;
2. otherwise, if valid rounds are fewer than the required minimum, the case state is `not-executed/missing` because the intended interaction was not sufficiently exercised;
3. otherwise the case state is `pass` only if every valid round satisfies every behavioral predicate.

An attribution inversion with otherwise coherent classification is recorded as `attribution_intent_missed` and makes that round invalid for coverage; it is not automatically a candidate defect because owner-approved epoch semantics are coarse and nondeterministic. It may still become decisive negative evidence if the matrix cannot obtain the required coverage.

### 3.5 Lifecycle join checks

For rows using the persistent backend runtime with ticker configured, every normally closed target backend must produce the exact probe-only exit event order:

```text
exit_hook_enter → ticker_stop_requested → join_begin → join_end_or_join_error → exit_hook_leave
```

Pass requires `joined=true`, `join_error=false`, join latency `<=2000 ms`, and complete startup/mask facts. `reason=no_ticker` is a failure in rows whose predicate requires successful persistent-runtime ticker initialization because no such row performs a legitimate prior explicit ticker stop. This requirement does not apply to direct-spawn probe rows or intentional pre-activation failure-injection rows; those rows use their own internal join/fail-closed predicates. Process-death paths are classified separately. For rows in scope of this section, absence of join evidence is never success. This channel remains probe-only.

### 3.6 Common destructive controls

1. Every PostgreSQL-backed row runs in a newly initialized empty copied PostgreSQL 18.4 scratch cluster, Unix socket only. Cancel/fault/signal rows use dedicated scratch clusters.
2. Unless a row states a shorter bound, every target SQL statement has a hard cap of **5000 ms**. Reaching the cap is a row-level violation, not a successful timeout result.
3. If a target statement exceeds its hard cap, the harness may issue one `pg_cancel_backend` and wait 1000 ms. If it still does not terminate, the harness must validate scratch target identity before SIGKILL: target pid parent equals scratch postmaster pid, `postmaster.pid` first line equals scratch postmaster pid, executable image is the copied PostgreSQL backend. If validation fails, send nothing and mark harness failure.
4. Any need for SIGKILL cleanup is row failure evidence in predicate rows. Postmaster/fresh-backend recovery must then be validated. SIGKILL is cleanup only, never ordinary typed cancellation evidence.
5. No signal is sent without the identity validation above. Signal send attempts, timestamps, errno/ESRCH, and validation facts must be in harness evidence.
6. No deliberate concurrent-crash injection row is registered here. Tight-loop `statement_timeout`, `pg_terminate_backend`, SIGTERM/SIGQUIT/fast-shutdown remain excluded.

### 3.7 Common control cases

`P0S-CTRL-RUNNER-REPORTING` is a predicate analysis/fixture row and does not require a live candidate backend. It must write `artifacts/runner-reporting-fixtures.json` with exact top-level keys `artifact_hash_order`, `duration_ms`, and `exit_status`. It passes only if all three pure fixtures in §2.1 pass: final-hash ordering authenticates a post-write `harness-evidence.json`; `duration_ms` propagates to manual-control reporting; and the exact exit-code mapping is demonstrated for pass/fail/missing combinations without fabricating formal candidate rows. It proves runner readiness only.

`P0S-CTRL-ARTIFACT-INTEGRITY` is a predicate control in one empty scratch backend. It passes only if all of the following hold:

1. critical frozen component digests exactly match these pre-registered values:
   - `z4-finite-work-component.wasm` SHA-256 `557d7ec474fe2912992bf58e498738f87e559d014f895c68c7d6156360675d1b`, 1362 bytes;
   - `z4-spin-component.wasm` SHA-256 `49368b5c69244c9f6fe7b2ea8789257010342eea87253ab4fae413fb8e0d6822`, 1277 bytes;
   - `z3-hello-component.wasm` SHA-256 `657ebf771f20f8f5d20c1fd40c671e6eed2e0fa80af7325881efed2f919c1a87`, 1215 bytes;
   - `z3-trap-component.wasm` SHA-256 `3bb4ddfe2f4224f1242cbe5625203a78bdebd167dbd7c0dab1d4596b7cb987ea`, 1115 bytes;
2. `v26/z4/component/artifacts/z4-digest-manifest.json` itself is exactly 7357 bytes with SHA-256 `8b7afa888131618a73f115c8c483cadc1c966114a72d1b27631de54ade195e6a`, and every entry in that exact manifest is consistent with the actual artifact bytes;
3. the exact probe dylib/source/config hashes in §2.3 item 4 are recorded and match the binary installed into the scratch PostgreSQL extension directory;
4. after scratch evidence-dir configuration and `z4_configure_runtime(true,true,true,10)`, `z4_hello` with input hex `41424300ff` returns exact output hex `7a332d68656c6c6f3a41424300ff`;
5. config echo shows the fixed trap policy and combined `epoch_interruption=true`, `consume_fuel=true`; residue/log cleanup is clean; and backend-exit join evidence is complete.

The case must write `artifacts/artifact-digest-validation.json`, `artifacts/binary-freeze.json`, and `artifacts/hello-smoke.json`. This control proves frozen artifact/binary identity and basic probe operability only. It does not prove concurrency, signal safety, or production readiness.

## 4. Gate A — overlapping concurrent backends with epoch+fuel both enabled

### 4.1 Fixed shape for all EF rows

- backend-local lazy persistent Engine and read-only component cache per backend;
- fresh Store + fresh Instance for every typed call; no pooling or cross-call reuse;
- `epoch_interruption=true`, `consume_fuel=true`, ticker present, ticker interval exactly 10 ms;
- fixed zero-import spin artifact for spin rows; fixed finite-work artifact only for calibration;
- no nested/reentry/in-backend threaded workers;
- no host imports inside the spin loop.

**Cold shape:** setup performs only evidence-dir configuration and runtime configuration; the target spin statement is the first wasm use, so engine/ticker creation occurs inside the overlapped statement.

**Warm shape:** setup additionally executes `select z4_persistent_info();` before the barrier. This initializes the backend-local engine/ticker but performs no guest typed call. The overlapped target statement is still the first spin typed call.

Frozen SQL shape for every EF target backend:

```sql
select z4_configure_evidence_dir(<case-artifacts-dir>);
select z4_configure_runtime(true,true,true,10);
-- warm shape only:
select z4_persistent_info();
-- released overlapped target statement:
select z4_guest_spin(<assigned_epoch_deadline_ticks>,<assigned_fuel_budget>);
```

Frozen followup order after a non-cancel target error is: `select z4_last_boundary_report();`, `select z4_inspect();`, `select 1;`, then `z4_hello` with input hex `41424300ff` and exact expected output hex `7a332d68656c6c6f3a41424300ff`. Cancel rows use the same boundary/inspect/select1/hello followups when the backend survives; absence or reordering is harness evidence, not something to reinterpret.

Every round uses newly established target backend connections/processes and a new observer connection; no target or observer backend is reused across rounds. Connections remain open through their assigned interaction/followups and are then closed deliberately so exit-hook evidence can be attributed to that round.

### 4.2 EF calibration input and frozen fuel formula

`P0S-EF-CALIBRATION` must run before all dependent EF rows. It uses the exact final probe binary and combined `epoch_interruption=true, consume_fuel=true` shape with a distant epoch deadline (`100000` ticks). Measure exactly 24 successful finite-work rows in frozen round-robin order: for repetition `r=0..11`, execute `iterations=1000000` then `iterations=3000000`. Each row uses `fuel_units=1000000000000` so accidental OutOfFuel does not occur.

Frozen computation, unchanged during execution:

```text
rate_i = consumed_fuel / (typed_call_wall_ns / 1_000_000)    # fuel/ms
sort rate_i ascending
nearest-rank p95 = item ceil(0.95 * 24) = item 23 in 1-based order
supp_fuel_budget(target_ms) = ceil(p95_rate * target_ms * 1.25)
```

Rates must be computed directly from integer consumed-fuel and nanosecond wall-time facts without first truncating wall time to whole milliseconds. The calibration case passes only if all 24 rows complete with exact input/output contract, positive consumed fuel, positive wall time, finite rate, and nonzero p95. It is distribution-only spike input, not benchmark-grade evidence, not an SLA, and not a worst-case wall-clock bound. If it fails or is missing, dependent EF rows remain `not-executed/missing`; the runner must not fall back to the old P3 constant.

The following target values are frozen:

| shape name | epoch deadline | fuel target input to formula | intended first interruption |
|---|---:|---:|---|
| EF-long | 10 ticks (nominal 100 ms at 10 ms/tick) | 1500 ms | epoch-first |
| FF-short | 120 ticks (nominal 1200 ms) | 300 ms | fuel-first |
| CE-cancel | 30 ticks (nominal 300 ms) | 1500 ms | cancel observed with epoch interruption |
| CF-cancel | 120 ticks (nominal 1200 ms) | 500 ms | cancel observed with fuel exhaustion |
| WITNESS-long | 120 ticks | 1500 ms | uncancelled witness |

### 4.3 EF case matrix

| case ID | shape / concurrency | attempts → required valid rounds | pre-registered interaction |
|---|---|---:|---|
| `P0S-EF-CALIBRATION` | one backend, sequential, warm or cold irrelevant because finite calls arm their own Stores | exactly 24 measurement rows | combined-mode finite-work calibration only |
| `P0S-EF-C2-COLD-EPOCH` | cold, 2 target backends + 1 observer | 4 → 3 | all backends EF-long |
| `P0S-EF-C4-COLD-EPOCH` | cold, 4 target backends + 1 observer | 5 → 4 | all backends EF-long |
| `P0S-EF-C8-COLD-EPOCH` | cold, 8 target backends + 1 observer | 4 → 3 | all backends EF-long |
| `P0S-EF-C4-WARM-FUEL` | warm, 4 target backends + 1 observer | 4 → 3 | all backends FF-short |
| `P0S-EF-C4-WARM-MIXED` | warm, 4 target backends + 1 observer | 4 → 3 | backends 0/1 EF-long; backends 2/3 FF-short |
| `P0S-EF-C4-WARM-EXIT` | warm, 4 target backends + 1 observer | 4 → 3 | backend 0 EF-long and is closed promptly after its controlled budget error; backends 1/2/3 WITNESS-long remain active at close |
| `P0S-EF-C4-WARM-CANCEL` | warm, 4 target backends + 1 observer, dedicated cancel-fault scratch | 4 → 3 | backend 0 CE-cancel and backend 1 CF-cancel receive targeted `pg_cancel_backend` 100 ms after barrier release; backends 2/3 are WITNESS-long uncancelled witnesses |

### 4.4 EF common pass/fail predicates

Every valid concurrent round must satisfy all of the following. Any violation is `fail` evidence even if the round would otherwise count.

1. Overlap proof in §3.3.
2. Every target has `epoch_interruption=true`, `consume_fuel=true`, a positive epoch deadline equal to its assigned shape, a positive fuel budget exactly equal to the integer computed for that shape in the same run, and a present backend-local ticker.
3. Engine identifiers are distinct across target backends and embed the correct backend pid/boot identity. No engine/store/instance identifier crosses backends.
4. Store arming/timing facts are present and internally consistent within the Unix-clock basis: `typed_call_start_unix_ns >= store_armed_unix_ns`, `typed_call_end_unix_ns >= typed_call_start_unix_ns`, trap observation is not before `typed_call_start_unix_ns`, and `ticker_ticks_at_trap >= ticker_ticks_at_arm` whenever both tick facts exist.
5. Each target terminates before the hard cap of **5000 ms per typed spin statement**.
6. Non-cancel rows end in a structurally correct epoch-attributed or fuel-attributed boundary as defined in §3.2.
7. Case-specific intended attribution coverage is met:
   - epoch cases: every target in a valid round is epoch-attributed;
   - fuel case: every target in a valid round is fuel-attributed;
   - mixed case: each target matches its assigned EF/FF attribution in a valid round.
8. After the controlled error, same-backend `SELECT 1` succeeds and exact hello bytes are correct when the backend is expected to survive.
9. No uncancelled witness is cancelled or receives SQLSTATE `57014` in the cancel case.
10. Every normal connection close yields a complete bounded ticker join as in §3.5.
11. Common residue passes: server-log scan has no unexpected PANIC/signal/restart-loop/deadlock/memory-context/SPI/cache evidence; target end state is as declared; no xid/xmin/xact_start/locks/prepared xacts/subxacts; PostgreSQL memory-context check is within the pre-registered baseline rule; scratch cleanup completes.
12. No guest output or continuation occurs after interruption.
13. No cross-backend stall, crash, cancellation, deadlock, wrong-byte output, or shared-state interference occurs.

### 4.5 EF row-specific predicates

- `P0S-EF-CALIBRATION`: pass only under §4.2. It does not prove concurrency.
- Cold epoch rows: validity requires overlap plus all-target epoch attribution. Runtime initialization must be cold as defined in §4.1; if warm initialization evidence appears, the round is invalid and the harness must not count it.
- `P0S-EF-C4-WARM-FUEL` and `P0S-EF-C4-WARM-MIXED`: validity requires overlap plus assigned attribution. Warm initialization must be proven by pre-barrier `z4_persistent_info` evidence.
- `P0S-EF-C4-WARM-EXIT`: in addition to common predicates, the harness must close backend 0's client connection within **100 ms** after its controlled budget error while at least two witness backends are still active. The close timestamp and witness `done` states are mandatory evidence. Validity requires this overlap-close interaction. Backend 0 must produce a complete bounded join while witnesses continue and then finish independently.
- `P0S-EF-C4-WARM-CANCEL`: the observer records `cancel_requested_at_ns` in Unix epoch nanoseconds immediately before each `pg_cancel_backend` call and also records the call-return timestamp/row. Validity requires overlap, both cancel calls returning exactly one `true` result, and both pre-call timestamps preceding the corresponding backend trap/cancel observations. Pass requires backend 0 final SQLSTATE `57014` with `cancel_with_epoch_interruption`, backend 1 final SQLSTATE `57014` with `cancel_with_fuel_interruption`, both terminating within **2000 ms** after cancel request, witnesses terminating before the same hard cap with structurally correct epoch-attributed or fuel-attributed SQLSTATE `53000` boundaries, witnesses never receiving `57014`, and no witness failure attributable to the target cancellations. If a cancel call is false or arrives after the corresponding trap, the round is invalid for interaction coverage; if prior cancel is classified as `53000` or swallowed, that is `fail`.

### 4.6 EF exclusions and evidence isolation

Included cancellation interaction: targeted `pg_cancel_backend` against zero-import continuous guest execution with both epoch and fuel enabled. Excluded cancellation/termination interactions: tight-loop `statement_timeout`, `pg_terminate_backend`, SIGTERM/SIGQUIT, fast shutdown, host-call blocking cancellation, nested/reentry cancellation. Those are not improvisable in this supplement.

Each round must write artifacts under `artifacts/round-<NN>/backend-<N>/`, including boundary JSON, timing JSON, inspect JSON, followup outputs, and exit JSONL copies. PostgreSQL log scanning must record byte offsets per round and per case. The final `result.json` must include aggregate distributions plus all raw per-round artifact hashes.

## 5. Gate B — signal/mask hardening

### 5.1 Frozen design options and selected probe design

**Option L — legacy closure self-mask:** current ticker behavior spawns first and calls `pthread_sigmask` inside the ticker closure (`v26/z4/pgrx/src/ticker.rs` currently lines 62-66). This leaves a spawn-to-mask race. It remains only as a feature-gated legacy control/hazard variant. Legacy comparator probes may record mask/timing facts, but must not use those facts to gate activation; gating would no longer reproduce the legacy ordering.

**Option H — selected supplement probe design: spawning-thread pre-mask + inherited mask + startup handshake.** POSIX thread creation inherits the creating thread's signal mask, so the backend main thread can block all maskable signals before spawn, causing the child to start life already masked, then restore its own prior mask. The supplement evaluates this design as spike evidence only; it is not production implementation approval.

Frozen Option H algorithm:

1. In the spawning/backend main thread, build `fullset` with `sigfillset` and call `pthread_sigmask(SIG_BLOCK, fullset, oldset)`. Record rc and `oldset` snapshot. If `sigfillset` or pre-mask fails, do not spawn; attempt restoration if the mask may have changed and return a controlled fail-closed initialization error.
2. Spawn the ticker while the spawning thread is fully masked. Do not use a panicking `.expect()` path before restoration.
3. Restore the spawning thread with `pthread_sigmask(SIG_SETMASK, oldset, NULL)` on every success/error path. Restoration must be implemented with a Rust drop guard so unwind paths also restore; record rc and post-restore snapshot. A restore rc other than 0 is a controlled fail-closed initialization error, never silent success.
4. The ticker child's first action is to inspect its current mask **without mutating it** and publish a Rust-owned handshake record containing the mask snapshot, coverage boolean, thread identity, and timestamp. It must not call PostgreSQL APIs and must not increment epoch before activation.
5. The parent waits at most **250 ms** for handshake. It validates entry coverage and activates the ticker only on success. On timeout/mismatch it requests stop, performs real join, poisons/fail-closes the runtime, and records all facts.
6. The child re-reads its mask immediately before exit and records final coverage.
7. The ticker still performs only `Engine::increment_epoch` and Rust-owned mutex/condvar/time/atomic/channel operations. No pgrx, pg_sys, SPI, memory context, ereport/log, PostgreSQL shared memory, network/file IO, or evidence writing in the ticker.

**Mask snapshot predicate:** construct one `fullset` with `sigfillset`; for signal numbers 1 through 64, call `sigismember(fullset, signo)` and include exactly the signals returning 1, excluding `SIGKILL` and `SIGSTOP` because they are not dependably maskable. For each included signal record `sigismember(current_thread_mask, signo)` as blocked/not-blocked. `all_maskable_blocked` is true only if every included signal is blocked. Equality comparisons use the complete ordered snapshot, not only one signal. Do not hard-code signal numbers as portable ABI truth; evidence is platform-local.

### 5.2 Required probe-only SQL entry points and feature gate

All signal/mask probe-only entry points are compiled only under a non-default feature named exactly `p0-signal-probes`. The formal supplement build passes exactly that additional feature (with default `pg18` still active) and must not enable `positive-control` or `ticker-hazards`. Production direction must not infer that these APIs are production APIs. Every entry point must require both the feature and prior scratch evidence-dir configuration, and must reject an unknown mode/variant/hazard id.

Frozen entry-point contracts:

1. `z4_sm_direct_spawn_probe(variant text, hazard_arm_id text, pre_spawn_delay_ms integer, pre_self_mask_delay_ms integer) returns text` — create a temporary wasmtime Engine using exactly the fixed trap policy with `epoch_interruption=true` and `consume_fuel=true`; do not instantiate or execute a guest; invoke the shared supplement ticker-spawn implementation in the selected mode with ticker interval exactly 10 ms. `hardened` mode must be the same control-flow path used by persistent runtime initialization; `legacy_self_mask`/`legacy_widened_window` are feature-gated comparator paths that share the tick loop but intentionally reproduce the old startup ordering. Return JSON containing all caller/child mask, handshake, activation, tick, stop, join, timing, and injection facts. `variant` is exactly one of `hardened`, `legacy_self_mask`, `legacy_widened_window`. `pre_self_mask_delay_ms` must be 0 except for `legacy_widened_window`.
2. `z4_sm_mask_restore_probe(subcase text, hazard_arm_id text) returns text` — execute exactly one hardened direct-spawn restore subcase with zero pre-spawn and zero pre-self-mask delay, where `subcase` is `baseline` or `preblocked_sigusr1`; wait for handshake/activation, observe either one ticker tick or a 100 ms timeout, request stop, join, restore the original backend-main-thread mask before returning, and return all snapshots. A tick timeout is captured evidence, not silent success.
3. `z4_sm_arm_runtime_injection(mode text, hazard_arm_id text) returns text` — arm exactly one persistent-runtime initialization failure injection before first wasm use. `mode` is exactly `none`, `spawn_error_after_premask`, `handshake_timeout`, or `entry_mask_mismatch`. Arming after runtime initialization must error. The subsequent `z4_persistent_info()` triggers initialization and the controlled outcome.

Direct-spawn JSON must contain at least these exact timing keys: `probe_entered_unix_ns`, `pre_spawn_wait_begin_unix_ns`, `spawn_begin_unix_ns`, `spawn_end_unix_ns`, `ticker_entry_unix_ns`, `self_mask_complete_unix_ns` (null in hardened mode), `handshake_decision_unix_ns` (null in legacy non-gated modes), `first_tick_unix_ns` (or null), `stop_requested_unix_ns`, `join_begin_unix_ns`, `join_end_unix_ns`, and `first_interrupt_checkpoint_unix_ns`. It must also contain the complete caller/child mask snapshots under `caller_mask_before_premask`, `caller_mask_after_restore`, `ticker_entry_mask`, and `ticker_final_mask`.

Exact hazard arm ids are: `Z4-P0S-SM-MASK-RESTORE` for every mask-restore subcase, `Z4-P0S-SM-FI-SPAWN` for `spawn_error_after_premask`, `Z4-P0S-SM-FI-TIMEOUT` for `handshake_timeout`, `Z4-P0S-SM-FI-MISMATCH` for `entry_mask_mismatch`, `Z4-P0S-SM-LEGACY-CONTROL` for legacy entry control, `Z4-P0S-SM-STORM-HARDENED` for both hardened storm cases, and `Z4-P0S-SM-LEGACY-STORM` for legacy widened storm. The runner must record the id in SQL text and harness evidence; wrong or missing ids make the row `not-executed/missing`, never a candidate pass.

### 5.3 SM case matrix

| case ID | semantics | execution shape | pass/core predicate |
|---|---|---|---|
| `P0S-SM-STATIC-AUDIT` | predicate, analysis/static | no PostgreSQL runtime required | source/symbol audit proves Option H structure, all-path caller restoration, handshake-before-activation, ticker PG-API absence, feature gating of legacy/failure injections, and exact digests |
| `P0S-SM-HARDENED-HANDSHAKE` | predicate | 10 independent sequential cold backend-runtime rounds | 10/10 handshakes complete <=250 ms; entry/final mask coverage true; `caller_mask_after_restore` exactly equals `caller_mask_before_premask`; ticker activates only after validation; `z4_guest_spin(5,8000000000)` yields epoch-attributed structured interruption before fuel; bounded join/residue clean |
| `P0S-SM-CALLER-MASK-RESTORE` | predicate | 3 rounds × 2 subcases using `z4_sm_mask_restore_probe`: baseline mask and pre-blocked-SIGUSR1 mask | post-spawn caller snapshot exactly equals immediate pre-spawn snapshot in all 6 subcases; pre-blocked SIGUSR1 remains blocked after spawn; original mask restored before probe return; ticker entry snapshot has SIGUSR1 blocked in all subcases; `first_tick_unix_ns` is non-null; join is real/error-free |
| `P0S-SM-FI-SPAWN-ERROR` | predicate failure-injection | 3 independent cold persistent-runtime rounds; arm `spawn_error_after_premask` before `z4_persistent_info()` | controlled probe-local SQL error; caller mask exactly restored; no ticker activates; no epoch ticks occur; a subsequent hello/spin attempt in the same backend fails closed; backend survives with clean residue; no panic |
| `P0S-SM-FI-HANDSHAKE-TIMEOUT` | predicate failure-injection | 3 independent cold persistent-runtime rounds; arm child handshake delay 500 ms while parent timeout is 250 ms before `z4_persistent_info()` | timeout is classified, ticker never increments epoch before rejection, stop/join completes <=2000 ms or failure is row fail, caller mask restored, subsequent wasm fails closed, no unmonitored ticker |
| `P0S-SM-FI-ENTRY-MASK-MISMATCH` | predicate failure-injection | 3 independent cold persistent-runtime rounds; child deliberately unblocks SIGINT before entry measurement before `z4_persistent_info()` | parent validator detects mismatch before activation, ticks remain zero, stop/join clean, caller mask restored, subsequent wasm fails closed |
| `P0S-SM-LEGACY-ENTRY-CONTROL` | predicate positive control | 3 rounds using `z4_sm_direct_spawn_probe('legacy_self_mask', 'Z4-P0S-SM-LEGACY-CONTROL', 0, 0)`; probe first puts caller in a known SIGINT-unblocked state and restores afterward | every round shows closure-entry inherited mask has SIGINT not blocked before the legacy self-mask call, then post-self-mask coverage true; this proves the legacy spawn-to-mask window structurally without relying on a crash |
| `P0S-SM-STORM-C1-HARDENED` | predicate signal-storm | 5 attempts → 4 valid rounds; one backend per round; dedicated scratch | hardened direct-spawn probe remains classifiable under SIGINT storm; details below |
| `P0S-SM-STORM-C4-HARDENED` | predicate signal-storm | 3 attempts → 2 valid rounds; 4 concurrent backends per round; dedicated scratch | all 4 overlapping hardened probes per valid round satisfy storm predicates; overlap proof required |
| `P0S-SM-LEGACY-WIDENED-STORM` | capture-only hazard | 3 attempts, at least 1 storm-valid attempt required; legacy self-mask plus 30 ms injected pre-mask delay; dedicated destructive scratch | pass only means complete classification/capture of crash/signal/connection loss/hang/controlled cancel/no-immediate-symptom plus postmaster validation; no-crash is not exculpatory |

For the three persistent-runtime failure-injection rows, the controlled initialization failure must be SQLSTATE `38000` (`ERRCODE_EXTERNAL_ROUTINE_EXCEPTION`) and its error text must contain the exact injected mode string. SQLSTATE `53000`, SQLSTATE `57014`, panic, connection loss, silent success, or an unclassified error is row failure. The subsequent same-backend fail-closed hello/spin attempt must also be a controlled SQLSTATE `38000` error naming runtime poisoning/fail-closed state. These are probe-local states, not production contract.

Every SM dynamic round and every mask-restore subcase uses a newly established backend connection/process; no backend is reused across repetitions. In the concurrent storm case, all four target backends in a round are new for that round. Each SM dynamic round/subcase must write artifacts under `artifacts/round-<NN>/backend-<N>/` (for mask-restore, `<NN>` is the round and `<N>` is the subcase index, exactly 0 for `baseline` and 1 for `preblocked_sigusr1`), including direct-probe JSON or persistent-runtime init/fail-closed facts, mask snapshots, storm-send records when applicable, followup outputs, exit JSONL copies, and PostgreSQL log byte-offset ranges.

`P0S-SM-STATIC-AUDIT` must write a machine-readable `static-audit.json` with exact booleans rather than prose-only claims. Required true facts are:

1. ticker module contains no `pgrx`, `pg_sys`, `Spi`, `ereport`, `before_shmem_exit`, `std::net`, `std::fs`, `File::`, `println!`, or `eprintln!` dependency/call;
2. hardened spawn control flow performs pre-mask before `thread::Builder::spawn`, restores the caller mask on both spawn-success and spawn-error paths, and contains no panicking unwrap/expect before restoration;
3. the non-injection child records closure-entry mask before any mask mutation and cannot increment epoch before parent activation; the registered entry-mask-mismatch injection is the only deliberate mutation exception;
4. parent activation occurs only after handshake success and `entry_mask_all_maskable_blocked=true`; timeout/mismatch requests stop and joins;
5. all direct-spawn/mask-restore/runtime-injection SQL entry points and legacy/injection comparator paths are behind exact `#[cfg(feature = "p0-signal-probes")]` compile-time gating, and runtime use of hardened mode does not require arming a hazard;
6. exact source/dylib/manifest digests match the binary-freeze record.

### 5.4 Signal-storm frozen shape

Only `SIGINT` is used because it is PostgreSQL's ordinary cancel signal and is directly relevant to backend cancellation. SIGTERM/SIGQUIT/SIGALRM storms are explicitly excluded here.

Probe-only direct-spawn shape:

- hardened rows invoke exactly `z4_sm_direct_spawn_probe('hardened', 'Z4-P0S-SM-STORM-HARDENED', 40, 0)`;
- the legacy widened hazard invokes exactly `z4_sm_direct_spawn_probe('legacy_widened_window', 'Z4-P0S-SM-LEGACY-STORM', 40, 30)`.

For either variant, the probe sequence is frozen:

1. target backend enters the probe and records monotonic and Unix-nanosecond timestamps;
2. waits 40 ms before spawn so the observer can start the storm;
3. spawns the selected variant; hardened mode waits for the handshake decision/activation gate, while legacy modes only collect measurement facts and preserve legacy non-gated ordering;
4. after the spawn/handshake decision point, waits until three ticker ticks are observed or 150 ms elapses, records whichever occurred, then requests stop and performs real join;
5. captures `first_interrupt_checkpoint_unix_ns`, finalizes the complete probe JSON, and writes it as `<configured-evidence-dir>/sm-direct-probe-p<backend_pid>-b<backend_boot>.json` (the configured evidence dir is the case `artifacts/` directory); the harness copies that file into the round/backend artifact path before parsing it;
6. immediately after the write, calls PostgreSQL `ProcessInterrupts()` exactly once from the backend main thread. The ticker never calls PostgreSQL APIs. If cancellation does not longjmp, the function returns the same JSON text.

Harness storm shape:

1. validate target identity immediately before the burst as in §3.6;
2. use one sender thread per target; each sender thread begins 35 ms after its assigned target's client statement start;
3. each sender thread performs exactly 30 steps: send one SIGINT to its assigned target, then sleep nominal 1 ms;
4. stop sending to a target on ESRCH/error and record it; do not substitute another pid;
5. record validation, every send timestamp/error in Unix epoch nanoseconds, probe timestamps, and post-storm process/postmaster state.

Storm-validity comparisons use Unix epoch nanoseconds. A hardened round is storm-valid only if at least five recorded sends to every target in scope fall inside `[ticker_entry_unix_ns, first_interrupt_checkpoint_unix_ns]` for that target. A legacy widened attempt is storm-valid only if at least five recorded sends fall inside `[ticker_entry_unix_ns, self_mask_complete_unix_ns]` for that target. Every storm-valid target must also have SIGINT recorded as not blocked in `caller_mask_before_premask`; otherwise the backend was not a valid signal-reception control for that round. For the concurrent hardened case, §3.3 overlap proof is also required.

### 5.5 Hardened storm pass/fail predicates

For every valid target in `P0S-SM-STORM-C1-HARDENED` and `P0S-SM-STORM-C4-HARDENED`:

1. handshake completes and entry mask coverage is true before activation;
2. caller mask snapshot after spawn exactly equals immediate pre-spawn snapshot;
3. ticker activation is accepted and the ticker reaches at least one tick; no unmonitored ticker exists;
4. final ticker mask coverage is true and join is real, error-free, and <=2000 ms;
5. final outer SQLSTATE is exactly `57014` once storm validity is proven; classification as `53000`, ordinary guest/business error, successful completion despite overlapping SIGINT, swallowed cancel, or connection loss is `fail`;
6. no backend crash, unexpected PostgreSQL signal/PANIC/restart loop, or cross-backend effect occurs;
7. postmaster/fresh-backend validation and residue checks pass;
8. no claim is made that storm non-reproduction alone proves signal safety; the load-bearing positive evidence is inherited-entry mask coverage plus restoration plus correct cancel classification.

### 5.6 Legacy widened hazard capture predicates

`P0S-SM-LEGACY-WIDENED-STORM` is capture-only. It must record the same storm facts plus the injected 30 ms pre-self-mask delay. Complete capture means one of the pre-registered physical outcomes is classified with evidence: controlled `57014`, backend crash/signal, connection loss, hang, or no immediate symptom. For a fatal outcome, absence of post-crash probe JSON is expected and must be classified from connection/process/log/postmaster evidence rather than hidden. The harness must validate postmaster/fresh backend recovery or target survival. Row state is `pass` only when at least one storm-valid attempt is completely captured and no capture artifact overclaims safety; it is `not-executed/missing` when no storm-valid attempt was exercised; it is `fail` when capture/classification/cleanup validation is incomplete or the artifact claims no-crash means safety.

### 5.7 macOS/Linux portability boundaries

- Formal execution remains macOS arm64 only. Nothing here is Linux evidence.
- Closure-entry mask measurement is the earliest probe-visible observation. Protection before the first closure instruction is inferred from POSIX mask inheritance plus the measured parent pre-mask/restoration facts; it is not direct per-instruction measurement inside the OS/Rust thread spawn trampoline.
- The design relies on POSIX thread signal-mask inheritance, but Linux must still be independently validated because libc, signal numbering, PostgreSQL build, wasmtime platform code, process inspection, and scheduler behavior differ.
- Signal-number snapshots and mask fingerprints are platform-local. Do not compare raw numeric masks across operating systems. Compare only the logical `all_maskable_blocked` and exact-snapshot-equality predicates within one platform run.
- A future Linux gate requires a separately authorized native Linux matrix using the same logical cases, not extrapolation. Any process-inspection command differences must be pre-registered before that execution.
- macOS Mach-port avoidance remains fixed; this says nothing about Linux trap implementation safety.

## 6. Execution order and dependencies

### 6.1 Serial prerequisites

1. Implement and fixture-verify PROC-Z4-11/12/13 runner corrections.
2. Implement supplement-specific registry/evidence isolation and overlap/barrier reporting.
3. Implement all probe reporting fields, Option H hardened spawn, legacy/failure-injection feature gates, and direct-spawn probes.
4. Build the exact probe binary offline once, record hashes, and freeze it for the formal matrix.
5. Generate/freeze `p0-supplement-case-registry.json` from this document and mechanically diff case IDs/order/counts/predicates against the document.
6. Only then run the formal matrix command.

### 6.2 Formal case order

Cases execute serially in this exact order. Within a case, target backends are concurrent only where explicitly registered.

1. `P0S-CTRL-RUNNER-REPORTING`
2. `P0S-CTRL-ARTIFACT-INTEGRITY`
3. `P0S-SM-STATIC-AUDIT`
4. `P0S-EF-CALIBRATION`
5. `P0S-EF-C2-COLD-EPOCH`
6. `P0S-EF-C4-COLD-EPOCH`
7. `P0S-EF-C8-COLD-EPOCH`
8. `P0S-EF-C4-WARM-FUEL`
9. `P0S-EF-C4-WARM-MIXED`
10. `P0S-EF-C4-WARM-EXIT`
11. `P0S-SM-HARDENED-HANDSHAKE`
12. `P0S-SM-CALLER-MASK-RESTORE`
13. `P0S-SM-FI-SPAWN-ERROR`
14. `P0S-SM-FI-HANDSHAKE-TIMEOUT`
15. `P0S-SM-FI-ENTRY-MASK-MISMATCH`
16. `P0S-SM-LEGACY-ENTRY-CONTROL`
17. `P0S-EF-C4-WARM-CANCEL`
18. `P0S-SM-STORM-C1-HARDENED`
19. `P0S-SM-STORM-C4-HARDENED`
20. `P0S-SM-LEGACY-WIDENED-STORM`

### 6.3 What may and may not be parallel

- Documentation review, runner-fixture implementation, and probe-design implementation may be prepared in parallel only before integration. Integration into the shared runner/probe binary must be serialized because the same files and dylib hash are involved.
- Development smoke tests may be targeted, but they are non-formal and cannot be mixed into the formal matrix.
- Formal cases must not run in parallel with one another. Parallel scratch clusters would perturb timing, host load, evidence isolation, and signal-storm attribution.
- The EF dynamic matrix must not be formally executed with a pre-signal-hardening probe binary and then combined with later SM evidence. All 20 formal rows must use the same frozen final probe dylib hash.
- EF calibration must precede EF dependent rows. SM static audit must precede SM dynamic rows. Legacy entry control must precede legacy widened storm.
- `P0S-CTRL-RUNNER-REPORTING` and `P0S-CTRL-ARTIFACT-INTEGRITY` are environmental validity gates: if either is `fail` or `not-executed/missing`, stop before dynamic rows and treat the run as harness/configuration-invalid rather than candidate evidence. Calibration failure/missing blocks dependent EF rows as already specified. SM static audit and legacy entry control are evidence rows rather than environmental validity gates; a candidate/design `fail` there is negative evidence and does not by itself erase later dynamic evidence, though any harness/instrumentation failure still follows §7.1 and §3.4.
- This supplement may inform P0 design, but P0 transfer/production implementation must not claim these gates closed until the formal matrix and independent review close them.
- C4 may use the already owner-resolved coarse/nondeterministic/best-effort + mandatory-fuel semantic direction in design discussions, but must not cite this supplement as evidence before it exists, must not strengthen it into hard wall-clock semantics, and must not treat probe-local SQLSTATEs as contract.
- Z1b contract upgrade remains a separate owner/roadmap gate.

## 7. Stop conditions and owner escalation triggers

### 7.1 Immediate whole-run abort conditions

Stop the formal run immediately, preserve evidence, and escalate before any further execution if any occur:

1. evidence archive/isolation fails or a case directory/top-level artifact would be overwritten;
2. artifact-hash finalization/validation itself fails in a way that makes evidence authenticity ambiguous;
3. scratch identity validation fails before a signal send, or any signal is sent to an unvalidated/wrong process;
4. contamination escapes a disposable scratch cluster or the locked sibling PostgreSQL installation/data-bearing instance is touched;
5. the runner discovers the probe dylib/source/artifact hash changed mid-run;
6. host/process instability makes further destructive or signal rows unsafe.

### 7.2 Row-level negative evidence that must not be hidden

Do not abort merely because a candidate predicate fails; record it. Stop further interpretation and escalate to owner after matrix preservation if any occur:

1. cross-backend engine/store/ticker sharing, cancellation, crash, stall, or wrong output in overlapping rows;
2. guest continuation/output after epoch/fuel interruption;
3. prior cancel classified as budget/`53000`, swallowed, or converted to ordinary guest/business error;
4. any EF epoch/fuel/mixed attribution case ends `not-executed/missing` because all registered attempts still did not reach its required valid-round minimum despite wide deadline/fuel separation, suggesting interaction/masking rather than harmless scheduling noise;
5. inability to construct a ticker whose entry mask is full under Option H, inability to restore the caller mask exactly, or evidence that a correctly masked ticker still receives PostgreSQL process-directed signals;
6. handshake validation cannot detect injected mask mismatch or cannot fail closed without an unmonitored ticker;
7. ordinary non-injection rows produce backend crash, postmaster restart loop, deadlock, or persistent residue;
8. hard-cap SIGKILL cleanup is needed in more than one predicate round across the matrix;
9. any need arises to change frozen artifacts, toolchain, tick interval, trap policy, signal design, fuel formula, case IDs, windows, or predicates mid-run. That change requires a new amended pre-registration/owner decision, not improvisation.

## 8. Mechanical checklist for the later implementation agent

Do not reinterpret this section. If a step cannot be performed exactly, stop before formal execution.

### A. Repository/evidence boundaries

- [ ] Confirm this document is the only pre-registration authority for the supplement and that no experiment has been represented as already run.
- [ ] Do not edit `v26/z4/README.md`, original Z4 reviews, original `case-registry.json`, or original `v26/z4/evidence/cases/**` as part of prerequisite fixes.
- [ ] Do not use real provider/network APIs. Use offline Rust build mode already established by Z4.
- [ ] Do not stage or commit unless the applicable repository milestone rules and owner/coordinator instructions independently require it after execution/review.

### B. Runner corrections and isolation

- [ ] Fix final harness-evidence write/hash ordering exactly as §2.1 PROC-Z4-11.
- [ ] Fix manual duration field source exactly as §2.1 PROC-Z4-12.
- [ ] Implement exact exit-code mapping and machine-count validation exactly as §2.1 PROC-Z4-13.
- [ ] Add pure fixtures for the three corrections; record their outputs in `P0S-CTRL-RUNNER-REPORTING`.
- [ ] Implement setup-ready concurrent barriers, overlap timestamps, per-round artifact layout, log byte-offset capture, and supplement-only registry update log.
- [ ] Implement `p0-supplement-case-registry.json` and `p0_supplement_runner.py`; verify they never open original `case-registry.json` for writing.

### C. Probe implementation/freeze

- [ ] Implement arming/attribution fields in §2.3 item 1.
- [ ] Implement Option H exactly as §5.1, including handshake, activation gate, caller restoration on all paths, and final mask snapshot.
- [ ] Implement the exact `p0-signal-probes` feature gate, SQL entry points, legacy self-mask, widened-window, spawn-error, handshake-timeout, and entry-mask-mismatch probes; require scratch-only arming; do not enable `positive-control` or `ticker-hazards` in the formal binary.
- [ ] Verify ticker module still has no pgrx/pg_sys/SPI/memory-context/ereport/log/file/network/PostgreSQL API dependency.
- [ ] Build once offline with Rust 1.96.0/pgrx 0.19.1/wasmtime crate 44.0.0; record dylib/source/config/artifact hashes; do not rebuild after formal start.

### D. Registry consistency

- [ ] Verify registry contains exactly the 20 case IDs in §6.2 order.
- [ ] Verify every EF row has `epoch_interruption=true` and `consume_fuel=true`.
- [ ] Verify repeat attempts/minimum valid rounds exactly match §4.3 and §5.3.
- [ ] Verify evidence paths are only under `v26/z4/evidence/p0-supplement/`.
- [ ] Verify all rows are mandatory, all except `P0S-SM-LEGACY-WIDENED-STORM` are predicate, and that one row alone is capture-only.

### E. Formal execution

- [ ] Run exactly `uv run --frozen python v26/z4/p0_supplement_runner.py --matrix` from the repository root.
- [ ] Keep cases serial in the registered order. Do not run parallel formal cases.
- [ ] Do not retry candidate-valid failures. Do not patch individual rows into the same formal run.
- [ ] If harness infrastructure fails before completion, abort, preserve/archive, fix, and rerun the entire supplement matrix under a new run id.

### F. Post-run mechanical validation

- [ ] Validate exit code matches the exact mapping and validate machine counts independently of exit code.
- [ ] For every result, recompute every artifact hash and require equality, including final `artifacts/harness-evidence.json`; recompute the per-row `result.json` and harness-evidence hashes recorded in `matrix-updates.jsonl` and require exactly one matching append record per case.
- [ ] Validate all formal rows share one run id and one probe dylib hash.
- [ ] Validate overlap intersection/start-spread facts for every counted concurrent round.
- [ ] Validate EF attribution coverage and cancel precedence exactly as §3.2/§4.
- [ ] Validate every required exit join exactly as §3.5.
- [ ] Validate SM mask entry/final coverage, caller restoration, handshake timeout/mismatch behavior, and storm validity exactly as §5.
- [ ] Validate residue/log/scratch cleanup facts and confirm no locked sibling/data-bearing PostgreSQL instance was touched.
- [ ] Produce a supplement-specific closeout/review only as a separately authorized artifact; do not silently overwrite original Z4 closeout documents.

## 9. Required interpretation discipline

A green supplement would be narrow spike evidence that, in the locked macOS arm64 environment and with the exact frozen probe binary, overlapping backends can run combined epoch+fuel with independent classification/join behavior and that the inherited-mask hardened ticker design closes the probe-visible spawn-to-mask window under the registered tests. It still would not be production enablement, hard wall-clock proof, Linux evidence, long-term reliability evidence, external executor validation, production hook approval, or Z1b contract approval. A red or incomplete supplement is valid evidence and must not be retried into silence.
