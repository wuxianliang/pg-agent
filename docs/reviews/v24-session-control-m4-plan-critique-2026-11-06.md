# v24 S0-M4 closeout plan critique — 2026-11-06

## Scope and baseline

- Plan reviewed: `docs/plans/v24-session-control-m4-closeout-2026-11-06.md` (830 lines).
- Export baseline reviewed **only** as requested: Lane 1, `prompt-exports/oracle-plan-2026-11-06-093020-plan-v24-session-con-0776.md:408-1178`, and Lane 2, `:1189-2053`. The composed prompt, selection, and codemap echo were excluded.
- Code checked at `main` @ `994860d` (verified with `git rev-parse --short HEAD`).
- D6=A, D7=A, and D8=B are accepted as settled. Findings below do not propose reopening them, changing `test_audit_m5.py`, adopting async setup, or moving `wait_check` into `v24/host/db.py`.
- Severity: **blocker** = can violate a core M4 invariant or make the proposed acceptance invalid; **material** = must be specified or corrected for a reliable implementation; **minor** = localized correction with limited blast radius.

## Findings

### C-1 — Per-run waiter deduplication is incompatible with cursor-specific `wait_check`

**Tag:** `contradiction` · **Severity:** **blocker**

**Evidence.** The plan requires at most one projection read per `run_id` for all waiters and reuse of the post-tick `observe()` projection (plan `:165`, `:354`, `:462`). It also makes `wait` cursor-aware through `wait_check` (plan `:496-503`). But `v24.wait_check` takes one `p_registration_generation`, `p_epoch`, and `p_after_event_seq`, and filters with `seq > p_after_event_seq` (`v24/sql/47_verbs.sql:96-129`). Two waiters on the same run can hold different event cursors or registration generations. One suffix page cannot answer both. Nor can `AgentRuntime.run_state()` supply the missing suffix: its `poll` events are always the first 64 (`47_verbs.sql:53-68`; `v24/ui/control.py:177-178`).

There is a second unstated ordering requirement: a run change must be detected from fresh run metadata **before** calling `wait_check` with the old cursor. Calling it for a new run with the old run's registration generation can produce `registration_stale`, hence `epoch`, where the API requires `run_started` (plan `:500-504`; API `docs/designs/v24-session-control-api-2026-11-05.md:488-496`). Lane 2 required both run-change and registration-reset handling (export `:1654-1669`).

**Precise correction.** Split the read into two levels:

1. Deduplicate fresh **run metadata** per `run_id`; this is what post-tick `observe()` can reuse.
2. For same-run event waits, deduplicate suffix reads by at least `(run_id, registration_generation, after_event_seq)`, or deliberately read from the minimum cursor and filter independently for every waiter with a defined page bound. Do not share an arbitrary page.
3. On `run_id` change, synthesize `run_started` before registration-stale handling and establish the new run's event position using its own generation.
4. Define the stale result shape as `{"stale": True, "run": <actual run object>, "events": []}` (or return a separately named full projection). Plan `:284` must not put an entire poll envelope under `run`.

Add a test with two waiters on one run whose cursors straddle event 64, another with different registration generations, and a run-switch test where registration generation also changes.

### C-2 — `prepare` crashes are routed to backoff, and the prepared crash window has no recovery test

**Tag:** `missing` · **Severity:** **blocker**

**Evidence.** The plan places `prepared` and `started` hooks in `prepare` (plan `:403-405`) but treats every `step` exception as a retryable scope fault, reserving `FAILED` for four exception types from `complete` only (plan `:371-377`). In code, model `prepared` and `started` raise before external IO (`v24/host/worker.py:970-986`), exactly where the proposed `prepare` will raise them. Thus a scripted `HostCrash("prepared")` or `"started"` gets a one-second scope backoff rather than the process-failure/recovery path.

The recovery matrix describes all three windows (plan `:520-527`), but W7 names no prepared-window recovery case (plan `:641`, `:739`), and the detailed crash/rebuild procedure covers only `finished` (plan `:747`). Lane 2 explicitly required both started-unfinished and start-intent recovery coverage (export `:1834-1842`); Lane 1 located all three hooks as recovery tools (export `:521`).

The plan's hook inventory is also model-only. Tool `started`/`finished` are at `worker.py:1048-1049` and `:1081-1082`; resource hooks are at `:1102` and `:1123-1124`. Tool/resource currently have **no** `crash_after == "prepared"` raise. A generic three-hooks-per-kind test would be wrong.

**Precise correction.** Classify `HostCrash`, `JournalCorrupt`, `HostContractError`, and `HostDBError` from `prepare` as fatal in the same way as `complete`; include dispatch-submission failure after `dispatch_started` in that recovery path. Do not keep ticking and sweeping a scope after a simulated process crash.

Add full owner/runtime/journal/store rebuild tests for all supported windows: prepared must not increment provider sends, started-unfinished must not replay an uncertain send, and finished-unsettled must settle the original outcome once without a duplicate final. Assert journal indexes, provider call counts, settlement counts, and final run projection. Keep the per-kind hook locations exact rather than adding new crash behavior for equivalence.

### C-3 — Journal debt maintenance was reduced to a startup-only, one-visit obligation

**Tag:** `missing` · **Severity:** **blocker**

**Evidence.** Lane 2 requires all three indexes to be maintained during roster passes, separates execution eligibility from ledger maintenance, and allows waiting/terminal/blocked-unknown runs to reconcile without starting new model/tool IO (export `:1547-1557`, `:1713-1727`). The plan instead excludes waiting, terminal, and blocked-unknown runs from the roster and adds `startup_debt_scopes` only until each scope has been stepped **once** (plan `:358-365`). Its debt handling is described only in startup recovery (plan `:510-527`).

This loses durable work after a transient settlement failure. `pending_settlements()` retains a finished effect until `settlement_committed` exists (`v24/host/journal.py:290-302`), and `_settle()` deliberately returns false without that record on a DB error (`v24/host/worker.py:1282-1288`). One unsuccessful startup visit followed by terminal-status roster exclusion can therefore strand the settlement until another process restart. A failed `step` can likewise consume the plan's “stepped once” condition without clearing debt.

**Precise correction.** Maintain a scope's debt until the corresponding journal indexes are clear, not until one visit has occurred. Separate:

- **execution eligibility:** running work may discover/claim new effects;
- **maintenance eligibility:** waiting, terminal, and blocked-unknown scopes may reconcile/settle/recover existing debt but must not dispatch new model/tool work, including resumed prepared work.

Carry `pending_work`/`recovery_has_more` into driver scheduling rather than dropping it from the step result. A bounded/debounced debt cache is acceptable; correctness must not depend on a full global scan every tick. Add a test where the first post-startup settlement fails transiently and a later pass succeeds without another restart, plus terminal/waiting debt tests that prove no new IO.

### C-4 — Start recovery omits the `host_request` hit path and the frozen-deferred distinction

**Tag:** `missing` · **Severity:** **blocker**

**Evidence.** Lane 2 requires a pending start to query `host_request` by its recorded run key: a hit completes binding/local commit without a second start; a miss freezes `recovery_pending` (export `:1715-1717`, with hit/miss tests at `:1840-1841`). The plan retains only the miss/freeze action and a general sentence that both intent and deferred phases must be handled (plan `:516`, `:525`). Current recovery checks only `phase == "intent"` and freezes it (`v24/session/service.py:233-255`).

The read already exists at `v24/host/db.py:170-171`; its result includes request bytes, response, and effect ID (`v24/sql/49_host_reads.sql:550-579`). No new `HostDB` read or SQL change is needed.

The two phases are not interchangeable. An `intent` left by process death may have no published response. A `deferred` receipt can already have been returned to a caller and must remain replay-stable. Lane 2's warning not to rewrite a frozen deferred response (export `:1588`) still matters under synchronous D7=A; it is not exclusively an async-setup concern.

**Precise correction.** Specify and test four cases: intent/request-hit, intent/request-miss, deferred/request-hit, and deferred/request-miss. On a hit, validate the recorded request/response identity and recover the actual run/binding without issuing `v24.start` again. On a miss, freeze without inventing a run. Never overwrite the original public deferred envelope or its replay bytes while restoring execution ownership. If D7=A's current fields cannot represent that distinction, record the minimal representation change or explicitly mark recovery incomplete; do not silently treat all deferred starts as abandoned.

### C-5 — Who owns a durable scope created before `v24.start` commits?

**Tag:** `question` · **Severity:** **material**

**Evidence.** `AgentRuntimeBackend.start()` creates a random scope and installs tools before calling `start_run` (`v24/ui/session_backend.py:52-76`; `v24/ui/control.py:93-117`). The session does not persist that scope/run binding until `complete_start` (`v24/session/service.py:178-194`; `v24/session/store.py:616-659`). A crash after scope creation/install but before `command_start` commits leaves no durable session-to-scope ownership record; the plan's request-miss freeze cannot locate or clean up that scope. The later post-command-start/pre-`complete_start` window is C-4's request-hit case. D7=A also says no new persistent fields (plan `:248`).

Lane 2's early binding callback/`pending_intent.binding` addressed this gap (export `:1579-1588`, `:1681-1683`), but the underlying ownership problem exists with synchronous setup too. This is not a request to adopt async setup.

**Precise correction / decision needed.** Decide whether M4 accepts orphaned pre-start scopes as a documented residual, or requires a minimal durable setup-ownership record written immediately after scope creation. If cleanup/adoption is required, specify how recovery finds the random scope and which work item persists it before W7. If no new field is truly allowed, prove an existing durable lookup can identify the scope; otherwise do not claim complete start-intent recovery.

### C-6 — `ThreadPoolExecutor.submit()` cannot implement the stated bounded command/tick scheduler

**Tag:** `contradiction` · **Severity:** **material**

**Evidence.** The plan specifies a single-worker owner executor, implements `call()` with `owner.submit(...).result()`, and has the pacer submit `tick` to the same executor (plan `:322`, `:340`, `:369`). It separately requires each round to process completion, then at most eight control commands, then one scheduling phase (plan `:349`). Independent executor tasks are FIFO; there is no central round in which to enforce that eight-command bound or prevent an existing command backlog from delaying the queued tick. Lane 2's bounded-round rule is at export `:1385`.

**Precise correction.** Use one owner loop with explicit completion, command, and tick scheduling: `call()` enqueues a request/Future, and the owner loop drains completion, at most eight commands, then one phase. Hosted `tick()` must run the same drain logic on the UI thread. The executor may host exactly one owner loop, but must not be a second, independent scheduling channel.

Also retain Lane 2's Future-cancellation rule (export `:1376-1383`): cancellation before execution skips the command; cancellation after durable intent does not roll it back, and receipt lookup is the recovery mechanism. Add a continuous-control fairness test and cancellation tests for both sides of the intent boundary.

### C-7 — The “short” observe phase is unbounded, and its revision cache is underspecified

**Tag:** `missing` · **Severity:** **material**

**Evidence.** Lane 2 explicitly bounds `AgentRuntime.advance()` with `max_pages`/`max_refresh` and rotates active-effect refresh (export `:1758`). The plan drops that mechanism and calls the existing `advance()` on every observed run (plan `:462`). Existing `advance()` reads every new-effect page and then rereads every active effect (`v24/ui/control.py:183-201`). A long history or large active set can therefore occupy the owner well beyond the one-second control target, despite the “short stage” label.

The plan also types `_status_cache` as `dict[run_id, str]` (plan `:331`) but requires action on every **revision** change (plan `:356`). A status string cannot detect a revision-only change.

**Precise correction.** Add bounded new-effect paging and bounded, persistent round-robin active refresh to the session observation path, with no loss of finalized-record deltas. Define an observation cache containing at least `(status, revision)` (or the detached projection), not just a status string. Test a run with more than one discovery page and more than 64 active effects while a control command arrives; also verify that UI effect delivery remains deduplicated by effect ID.

### C-8 — Stop timeout and cleanup ordering need mutually exclusive branches

**Tag:** `contradiction` · **Severity:** **material**

**Evidence.** Plan `:379` lays out one arrow sequence: wait for exec (finish it if complete, leave it unfinished otherwise), resolve waiters, flush, close backend, and shut down executors. Plan `:380` then says timeout throws while resources and locks remain held and rollback is forbidden. The former can be read as closing the DB/journal after an unfinished dispatch; the latter correctly forbids it. Lane 2 makes successful finish a prerequisite to flush/close and retains all resources on timeout (export `:1387-1399`). Its `test_stop_timeout_preserves_resources` (export `:1813`) disappeared from the plan's named tests.

**Precise correction.** Write separate branches:

- **Quiesced:** no new prepare, completed outcome finished exactly once on owner, successful `store.flush()`, backend close, lock release, executor shutdown, `STOPPED`.
- **Timeout/failure:** admission stays closed, no backend close or lock release while completion is still possible, no rollback, and a later `stop()` may wait again. Preserve the unfinished journal window for restart.

Specify flush/close exception handling and exactly-once lock release as well. Restore named tests for stop timeout, a later successful retry, flush failure, and rollback refusal at each non-quiesced state.

### C-9 — The data-dir lock has no assigned lifetime owner or explicit UI/rollback handoff

**Tag:** `absent-both` · **Severity:** **material**

**Evidence.** The real lock is an fd returned by `acquire_lock()` (`v24/ui/env.py:64-77`). Chainlit acquires it before constructing runtime/store (`v24/ui/app.py:160-200`) and holds it through `store.flush()` and runtime close, releasing only at `app.py:683-697`. The plan says `SessionService.open()` acquires the lock on a new owner thread (plan `:314`), but the driver's owned fields omit the fd and `stop()` omits its release (plan `:331`, `:379`). Rollback text variously says stop → acquire → archive/restore (plan `:573-575`) and stop/flush/close → release → restore (plan `:765`).

Consequently, the plan does not say whether hosted service reuses Chainlit's existing fd (it must not acquire the same data-dir lock again), when a second headless process gets `already_running`, or who releases after construction/stop failure. It also does not answer the requested flush-versus-rollback interaction: compliant rollback cannot safely read/archive files until the service has finished flushing while holding the same lock.

**Precise correction.** Assign the fd to one explicit lifecycle owner. Headless `open()` acquires before store load and releases exactly once only after successful quiesce/flush/close; construction failures clean up in reverse on the owner. Hosted mode reuses the existing Chainlit fd and never calls a second acquiring `open()` on the same directory. Two processes opening one `data_dir` need an explicit test.

For rollback, either document stop → release → nonblocking reacquire, with a competing opener causing `service_running` and zero restore writes, or define a same-fd handoff for a guaranteed coordinated rollback. Both are safe only if flush precedes release and every archive/restore write is under the lock; do not leave the two current orderings coexisting. Inject a stop/flush fault and prove no concurrent rollback write.

### C-10 — W4 depends on a lock module scheduled after its consumers

**Tag:** `contradiction` · **Severity:** **material**

**Evidence.** W4 includes `locking.py` and requires factory/lock/resource construction as one atomic boundary (plan `:638`, `:649`). Yet `v24/session/locking.py` and the `ui/env.py` re-export are assigned to W9 (plan `:598`, `:608`), and W9 depends on W6 (plan `:643`). Thus the W4 headless factory is scheduled before its required lock implementation.

**Precise correction.** Move the common lock extraction and `ui/env.py` re-export into W4 (or an earlier prerequisite). Keep only rollback acquisition, archive changes, and rollback tests in W9. Add the Chainlit reuse/two-process tests before enabling the ON path.

### C-11 — ON construction omits runtime creation, `store.read_run`, and failure cleanup

**Tag:** `missing` · **Severity:** **material**

**Evidence.** The ON composition sequence constructs `AgentRuntimeBackend`, then service and driver (plan `:533`), but `AgentRuntimeBackend.__init__` requires an already constructed runtime and env (`v24/ui/session_backend.py:26-31`). The existing owner constructs `AgentRuntime` and then `SessionStore(data_dir, read_run=self.run)` (`v24/ui/app.py:197-199`; `run` delegates at `:227-228`). The separate `SessionUiBackend` facade is said not to own runtime/store, so the actual owner/factory must be named.

Lane 2 explicitly included binding `store.read_run` and reverse-order cleanup after any open failure (export `:1326-1338`); both are absent from the plan's `open()` sequence. Without `read_run`, `SessionStore.history()` silently omits assistant finals when constructing later-run seed history (`v24/session/store.py:761-775`).

**Precise correction.** Define one owner-thread builder that returns lock fd, env, runtime, store, backend, service, and driver, with clear close ownership. Give the factory the store (or a `read_run` callback), bind it before recovery, and clean up in reverse after every construction/recovery failure. Add a steer-to-new-run seed-history assertion and fault-injection tests at lock, runtime/journal, backend, and recovery initialization. Update backend-regression coverage for the shared preflight's resource release.

### C-12 — Idle, closed, and removed sessions have different waiter outcomes, but only removal is mentioned

**Tag:** `missing` · **Severity:** **material**

**Evidence.** The API defines `terminal` to include `idle`/`closed`, and removed/unknown sessions to produce single-session `not_found_or_denied` or the multi-session errors map (`docs/designs/v24-session-control-api-2026-11-05.md:488`, `:530-532`). Lane 2 explicitly retained idle/closed alignment (export `:1669`). The plan mentions unknown/removed sessions (plan `:484`) but drops idle/closed behavior and all mid-wait close tests.

Code currently returns `idle` for an active session without a run (`v24/session/wire.py:293-304`), while `snapshot()["terminal"]` excludes `idle` (`wire.py:337-352`), so reusing `wire.wake_reason` unchanged cannot meet the API. Closed retained rows do map to `closed`; the legacy close path used by the plan instead calls `store.remove()` (`v24/ui/app.py:642`, `:669`), which makes the waiter unknown.

**Precise correction.** Specify and test all three cases: idle and retained-closed produce immediate `terminal` with run-change priority preserved; removed produces the existing unknown-session error shape. Ensure every close/remove path marks the session dirty so resolution is prompt rather than dependent only on the sweep. Add single- and multi-waiter tests where close/removal races a pending wait.

### C-13 — The waiter deadline/reaping protocol lost the grace/idempotency rule needed by its own race

**Tag:** `missing` · **Severity:** **material**

**Evidence.** Lane 1 specifies reaping cancelled handles or handles past `deadline + 0.5s` (export `:837-845`). The plan retains owner expiry cleanup and exactly-once publication (plan `:170-171`) plus caller-deadline `final_evaluate_and_unregister` (plan `:482-484`), but drops the grace period or any equivalent retention rule. A sweep can therefore reap at the deadline just as `Event.wait()` returns false; the caller's final owner call then finds no registered result. If the driver has entered FAILED/STOPPING, `driver.call` can also reject that final call (plan `:340`) even though a result was already published.

**Precise correction.** Make finalization idempotent at the handle, not merely at the table lookup: a published result is always returned, a deadline cannot overwrite it, and repeated unregister/cancel calls return the same outcome. Retain completed handles until caller acknowledgement or for a defined grace interval (Lane 1's 0.5 s is one concrete option). Define the caller fallback if its final owner call is rejected after stop/failure. Restore explicit cancellation-reaping coverage (Lane 2's `test_waiter_cancel_reaped`, export `:1813`) and add sweep-vs-deadline, wake-vs-deadline, and stop-vs-deadline races.

### C-14 — Task identity/driver epoch is named but not carried through completion validation

**Tag:** `missing` · **Severity:** **material**

**Evidence.** The driver slot is said to contain a task identifier and driver epoch (plan `:331`), but `PendingDispatch` has no unique task ID or epoch field (plan `:388-391`), and the completion step simply calls `backend.complete(scope, token, outcome)` (plan `:351-354`). Lane 2 requires task ID plus driver epoch in the result and validation/deduplication before writing `dispatch_finished` (export `:1413-1417`, `:1440-1446`, `:1774-1779`).

**Precise correction.** Carry an opaque task ID and driver epoch through `PendingDispatch` and `DispatchOutcome`; validate them on owner before any journal write. A duplicate valid completion is consumed once; a stale-epoch/mismatched completion cannot finish the current slot. Define whether that mismatch is ignored as stale or treated as a contract fault. Add duplicate-callback and stale-callback tests asserting exactly one `dispatch_finished` and one settlement.

### C-15 — `split_equivalence` is too weak to prove journal/recovery equivalence

**Tag:** `missing` · **Severity:** **material**

**Evidence.** The proposed test compares only journal `event_type` sequence and settled outcome (plan `:748`). Lane 2 requires synchronous and staged paths to match outcome, journal semantics, and kernel projection (export `:1984-1988`). Current recovery depends on much more than event type: claim/token, request digest, prepared input, raw response, mapping, assistant/tool messages, and outcome bodies are all journaled (`v24/host/worker.py:963-1019`, `:1074-1080`, `:1118-1122`), and settlement retry depends on those fields (`:754-798`, `:1282-1288`).

**Precise correction.** Compare canonically normalized full journal records (with explicitly justified nondeterministic fields such as timing), settled DB effect/outcome, run projection, finalized presentation records, and adapter/handler call counts. Cover model/tool/resource, no-IO failure branches, cancel-during-execute/late settlement, and resume/reconcile. Keep `run_once` statistics and ordering assertions. For `inflight_same_scope_noop`, assert zero DB **and zero journal** operations, matching plan `:415`, not only the W3 shorthand.

### C-16 — V3 is simultaneously complete and open, and its lease argument is not an invariant

**Tag:** `contradiction` · **Severity:** **material**

**Evidence.** Plan `:425` marks V3 completed and claims the in-flight effect's lease is unexpired, while plan `:435-438` and `:812-815` again require V3 before W3/D7-A. The code verifies scope filtering (`v24/host/worker.py:761-765`, `:815-828`, `:831-848`), but it cannot verify a future `inflight` field that does not yet exist. Lease duration is computed at claim time (`worker.py:919-922`); there is no refresh or guarantee that it remains positive until an offloaded call finishes. Current orphan handling explicitly compares remaining lease time (`:824-828`).

**Precise correction.** Mark only the static scope-filter facts as verified. Do not use “lease remains unexpired” as the safety proof. The D7=A guard must make same-scope reentry return before DB/journal work and constrain other-scope recovery/discovery independently of the current lease value; any journal-wide scan must explicitly exclude the live effect ID. Resolve the V3 wording before implementation and validate the actual guard with an artificially expired in-flight lease. This does not change the settled D7=A choice.

### C-17 — Cursor text says “event count” where the contract requires a sequence number; one file assignment is wrong

**Tag:** `wrong` · **Severity:** **minor**

**Evidence.** Plan `:499` correctly says the last returned event, but plan `:502` says an ordinary epoch preserves the page's returned **event count**. `event_seq` is the global `v24.events.seq`, not a page length (`v24/sql/47_verbs.sql:120-129`; API `docs/designs/v24-session-control-api-2026-11-05.md:492`, `:526`). Advancing 100 → 164, not by a count of 64, is the required behavior.

Plan `:595` also assigns “ordinary epoch does not reset cursor” to `wire.py`. The faulty reset exists only in `SessionService._wait_response` (`v24/session/service.py:635-638`); `wire.py:270-290` computes wake reasons and has no reset branch.

**Precise correction.** Use “the last actually returned event's `seq`; if no event is returned and there is no registration reset, retain the prior valid cursor position.” Confine the ordinary-epoch reset fix to `service.py` and its tests; list `wire.py` only for the snapshot deep-copy work (and C-12's idle fix if adopted).

### C-18 — `test_real_entry.py` does import and compare `audit_m5.runtime_source_hashes`

**Tag:** `wrong` · **Severity:** **minor**

**Evidence.** Plan `:135` says the file does not reference `audit_m5.runtime_source_hashes`. It does so in a function-local import at `v24/ui/test_real_entry.py:350-353`, and `measurement_contracts()` is executed from `main()` at `:602-610`. Checking only top-level imports missed it.

The narrower historical-hash conclusion remains correct: `audit_m5.py:903-904` compares the old recorded summary value with `HISTORICAL_TEST_SHA256`, not the current working-tree file. The live test compares two freshly computed source maps (`audit_m5.py:103-110`; `v24/ui/real.py:120-126`).

**Precise correction.** Replace the plan's C9 with: “`test_real_entry` has a live local dependency on `audit_m5.runtime_source_hashes`; retain and run that equality check after source changes. Extending the test does not by itself violate the separate historical-evidence hash.” Do not skip Lane 1's V5 on the basis of the plan's current C9.

### C-19 — The browser-manifest hash is not a named constant at the cited location

**Tag:** `wrong` · **Severity:** **minor**

**Evidence.** Plan `:233` says to AST-extract `browser_manifest_hash` at approximately `audit_m5.py:945`. The actual hash is an inline string literal in the comparison at `v24/ui/audit_m5.py:968-969`; `browser_manifest_hash` there is the following check-label string, not a constant assignment.

**Precise correction.** AST-extract the expected hash operand from the `check(digest(browser_manifest) == '<hex>', 'browser_manifest_hash')` call at line 969, or pin that exact full literal with its source citation. Do not look for a `BROWSER_MANIFEST_HASH` assignment or use line 945. `RETAINED_MANIFEST_SHA256` at line 26 is a real named constant and needs no such special case.

### C-20 — “Source SHA before/after” has no defined source set or negative verification case

**Tag:** `absent-both` · **Severity:** **material**

**Evidence.** Plan `:567` requires source hashes before/after every one of the 34 commands and failure on change, but never defines which files are “source.” A whole-repo interpretation is neither correct nor stable: tests create runtime data, while the historical `CURRENT_SOURCES` explicitly excludes `v24/session/**` (`v24/ui/audit_m5.py:55-61`). The existing M5 runtime map also omits `v24/session/**` (`v24/ui/run_m5_checks.py:40-47`), so copying either map verbatim would miss the main new implementation.

The assertion is satisfiable with a deliberate map. The current M4 runner already sets `PYTHONDONTWRITEBYTECODE=1` for children (`v24/ui/run_m4_checks.py:47-52`). The inspected UI drift test mutates only a disposable SQL copy and restores it (`v24/ui/test_ui_gate.py:812-842`); the inspected real-entry and backend fixtures use temporary directories. No inspected gate requires a tracked-source write.

**Precise correction.** Define a stable manifest covering all code under test, explicitly including `v24/session/*.py`, relevant host/ui/plugins/skills/sql/load/setup files, and the runner/manifest itself. Exclude `.uidata`, evidence, logs, caches, and scratch; keep the acceptance log directory outside the hashed source set and `PYTHONDONTWRITEBYTECODE=1`. Add runner-contract cases where a synthetic gate modifies a tracked source file (must fail) and where it writes only runtime/scratch data (must not be misreported as source drift).

### C-21 — OFF lazy-import isolation dropped `session_backend`

**Tag:** `missing` · **Severity:** **minor**

**Evidence.** Lane 1 requires OFF not to import `v24.session.driver` **or `v24.ui.session_backend`** (export `:604-612`). The plan changes that list to `v24.session.driver` / `v24.ui.session_app` (plan `:210`), even though ON lazily constructs `AgentRuntimeBackend` from `v24.ui.session_backend` (plan `:533`).

**Precise correction.** Assert OFF does not import all three ON-only modules: `v24.session.driver`, `v24.ui.session_backend`, and `v24.ui.session_app`. Keep the existing `v24.ui.sessions` compatibility import, which merely re-exports the already used store (`v24/ui/sessions.py:1-20`); this is not the ON-only adapter.

### C-22 — The verification table has malformed rows and inconsistent done-when names

**Tag:** `contradiction` · **Severity:** **minor**

**Evidence.** Plan `:738` and `:742` contain three cells under a two-column table. `wait_check_forwarded` exists only in the stray third cell at `:738`, making its authoritative status ambiguous. W8's done-when names at plan `:642` (`switch_off_legacy_path`, `switch_on_routes_through_service`) differ from the fixed test list at `:740` (`switch_off_is_byte_identical`, `switch_on_full_lifecycle_headless`).

**Precise correction.** Collapse each malformed row to two cells, retaining `wait_check_forwarded` in the actual case column. Use one canonical name per test in work items, the fixed list, and acceptance docs. Clarify that OFF equivalence is behavioral/source-isolated as intended; `app.py` itself necessarily changes to add the composition switch.

### C-23 — Does M4 accept the existing two-file partial-commit risk, or must rollback/stop handle it now?

**Tag:** `question` · **Severity:** **material**

**Evidence.** Turns and sessions are separate files. Existing completion methods write turns and then sessions (`v24/session/store.py:457-458`, `:492-493`, `:658-659`), so a failure between them leaves a durable partial commit despite `complete_start`'s “one atomic write” wording (`:616-621`). Rollback likewise replaces sessions and then turns independently (`v24/session/rollback.py:112-117`). The plan acknowledges cross-file staging only for the unselected async/typed-turn design (plan `:582-584`), but D7=A does not remove the existing failure window. Stop's final `flush()` cannot repair a turns-only write that already escaped.

**Precise correction / decision needed.** Decide explicitly whether this pre-existing partial-write risk is an accepted M4 residual or part of the new stop/rollback integrity acceptance. If accepted, document it and correct atomicity claims without importing Lane 2's whole typed-turn design. If it must be closed, specify minimal fail-closed load/recovery semantics and schedule them before W7/W9; include failure injection between the two writes. A lock excludes concurrent writers but cannot make two `os.replace` calls one transaction.

## Verified as correct (focused checks actually performed)

- **Service references:** public methods are at `start` `v24/session/service.py:132`, `recover` `:217`, `steer` `:308`, `respond` `:520`, `wait` `:733`, `cancel` `:755`, `poll` `:909`, and `snapshot` `:972`. `_read_state` is `:605-633`, `_wait_response` `:635-658`, wait loops `:660-731`, and the six notify sites are exactly `:193`, `:439`, `:517`, `:600`, `:815`, `:896`. The seven bare `WireError` names and the ordinary-epoch reset diagnosis are correct.
- **Store/receipt diagnosis:** `get()` returns live rows (`v24/session/store.py:317-322`), `flush()` serializes live lists (`:304-313`), and the six named receipt-writing methods are present at `:386`, `:411`, `:436`, `:460`, `:591`, and `:616`. The `steer(wait=true)` receipt-alias mechanism is real. `MAX_BINDINGS=200` and `MAX_RECEIPTS=256` are at `:26-27`.
- **Runtime references:** `AgentRuntime.advance` is run-keyed at `v24/ui/control.py:183-201`; `drive` binds `_active_run` at `:206-220`; install's inline worker loop is `:112-117`; generation rereads/RPCs are `:221-225`; `close()` is `:283-285`. D8's use of `_rpc` is consistent with existing control calls.
- **Worker phase order/recovery:** `run_once` is at `v24/host/worker.py:651-698` with the plan's stated order. `_reconcile` and `_orphan_state` filter by scope (`:754-798`, `:812-829`), and `_expired_claims` is scope-bounded through `host_effects(scope, ...)` (`:831-850`). Model crash-hook lines cited in the plan are correct; C-2 records the additional per-kind facts.
- **Poll versus `wait_check`:** the plan's asymmetry is exact: poll returns the first 64 regardless of `p_after_revision` (`v24/sql/47_verbs.sql:53-68`), while `wait_check` applies `seq > p_after_event_seq` (`:120-129`). `50_permissions.sql:32-35` grants both to `v24_admin`, `v24_service`, and `v24_operator`; the runtime control connection uses the admin role (`v24/ui/env.py:54-60`, `v24/ui/control.py:52-57`). D8=B therefore needs no SQL permission change.
- **D8 static-guard check:** `v24/s12/test_g11.py:184-197` checks test imports and two worker-source strings, not `AgentRuntime`'s method set or control SQL. `v24/s13/test_wiring.py` has no `AgentRuntime`, `control.py`, `wait_check`, or `SELECT v24` assertion. No inspected static guard blocks the chosen control.py route.
- **M5 constants/evidence rules:** `RETAINED_MANIFEST_SHA256` and `HISTORICAL_TEST_SHA256` are at `v24/ui/audit_m5.py:26-27`; the latter is checked against historical summaries at `:903-904`. `CURRENT_SOURCES` includes both audit scripts and excludes session files (`:55-61`). The full resume-baseline SHA in the plan's source review is present at `docs/reviews/v24-ui-m5-incomplete-checkpoint-2026-11-03.md:52`. Both audit scripts first became tracked in `da293a9daad2d721f581aa4024a52494a0348e6c`, as the plan expected.
- **V-D6:** `audit_m5.py:804-807` requires `--output` under `EVIDENCE`, and `current-sources.json` is derived from that output directory. The optional outside-evidence probe is therefore not applicable; omission plus a deviation note is the correct branch.
- **Deepcopy probe:** current persisted store values are JSON-oriented, `now()` returns an ISO string (`v24/session/store.py:35-36`), and `Json` is used on outbound RPC parameters (`v24/ui/control.py:171`, `:225`) rather than as a stored envelope value. A local no-network probe confirmed `copy.deepcopy()` succeeds for both `psycopg2.extras.Json` and timezone-aware `datetime`. No currently stored envelope type was found that disproves the proposed copying. Keep `WaiterHandle`, execution tasks, futures, connections, and locks outside generic public `driver.call` results.
- **Runner arithmetic/entry contract:** the 34-command arithmetic in plan §7.2 is correct (16 + 4 + 7 + 3 + 1 + 1 + 2). The real-entry expectations `not_requested`/0 and flag-without-key `credentials_absent`/2 are correctly separated, and `test_real_entry.main()` checks persistent metadata before/after (`v24/ui/test_real_entry.py:602-613`).
- **Close idempotence:** `HostDB.close()` returns early when already closed (`v24/host/db.py:105-114`), and `HostJournal.close()` clears its fd before conditional unlock/close (`v24/host/journal.py:201-208`). The recovery test's redundant explicit `rt.close()` after driver-owned close is not itself a double-unlock defect, though exactly one owner should still be specified under C-8/C-11.

No database, provider, Chainlit service, or full gate was run for this critique. Verification consisted of the named source/export reads, read-only Git queries, focused content searches, and the local deepcopy probe described above.
