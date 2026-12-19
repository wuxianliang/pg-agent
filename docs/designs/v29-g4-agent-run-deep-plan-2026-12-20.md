# V29 G4 — Agent Run deep plan

Date: 2026-12-20  
Gate: G4 (Agent Run)  
Status: implemented (G4 S0–S2); see the G4 conformance matrix and deviation ledger  
Authoritative design: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §5.6–§5.8, §9, §10, §13  
Starting revision: `c4bae2c`

## 0. Measured starting baseline

The implementation is judged against the tree, not against memory.

- G3: 22 gates / 632 cases green; repository-wide aggregate 15/15; G1
  `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`.
- G3s: static `63` cases and live `277` cases green on the G3 chain.
- At the measured start (`c4bae2c`) G3 closure included D-G3-01, while the
  general-purpose `LedgerPort` remained a non-claim (`revalidate`/`settle`/
  `reconcile_original` not proven end-to-end against live PostgreSQL).
  Concurrent independent-review commits `3f04df8` and `6650f97` (2026-12-20)
  subsequently reopened D-G3-01. This plan and the G4 closeout therefore report
  the G3 gates as green but do not restate G3 closure or a permit lifecycle;
  every G4 document that restates the G3 baseline keeps the `LedgerPort`
  qualifier.
- G4 must not modify the frozen `v29/cordis/schema_v2.sql`,
  `v29/cordis/guarded_ddl_manifest.json`, `v29/exec/schema_v1.sql`, the G1/G2
  receipt and manifest artifacts, or generated `v29/exec/native/v25-core/**`.
- The G3 regression command needs the Rust 1.96 toolchain on `PATH`; the
  accepted reproduction command is run with
  `export PATH="$HOME/.cargo/bin:$PATH"`.

## 1. Hard gate and scope

G4 must deliver a vertical closure:

```text
one session -> one run -> model/tool loop -> terminal publication
```

and prove the required matrix:

- tool batch: all siblings terminal before the next model continuation;
- terminal: final, model failure, and budget exhaustion reach a canonical
  terminal status;
- unknown: an unknown model/tool child creates open debt and never produces a
  fabricated success or an automatic retry;
- blocked_unknown: the run stops at `blocked_unknown`; a resolved/accepted
  unknown debt permits an explicit `terminal_blocked` publication, not a
  return to `running`.

G4 also implements the six public session verbs (`start`, `poll`, `wait`,
`cancel`, `steer`, `respond`), the terminal barrier, terminal successor
steering, and the second public contract surface (`v29-session-api/v1`). It
reuses G2's ported model/tool loop and five-mode event kernel; it does not
re-port or replace them.

### 1.1 Out of scope / explicit non-claims

- No live provider/network IO; all gates use deterministic fake providers.
- No wasm execution, host import, or multi-language backend (G5–G7).
- No new session schema, second command receipt store, or second authority
  table for SessionBinding/Request/SuccessorReadiness.
- No general-purpose PostgreSQL `LedgerPort` claim (the D-G3-01 qualifier stays).
- No automatic release of an unknown/spent dispatch and no silent retry of an
  unknown external action.
- Full operator surfaces (`run_reconcile`, `run_compensate`, `run_cancel`,
  `barrier_resolve`, `request_resolve`) remain outside the G4 hard gate unless
  explicitly named in a stage below; G4 only consumes the existing
  `debt_resolve` authority for the blocked-unknown matrix.
- Event five modes remain owned by the G2 event kernel. G4 proves the boundary
  between event modes and the terminal barrier, not a second implementation.
- No model-originated waiting interaction is claimed unless the stage table
  below explicitly includes and tests that path; the public `respond` verb is
  nevertheless implemented against the V24-compatible authoritative
  `runs.interaction` value.

## 2. Reuse audit: V24/V25/V26/V27 before new code

The implementation starts from the repository's already-proven assets.  The
decision is **adapt by function, not copy by directory**: each row below names
the exact reusable function/module, the V29 target, and the rejected reuse.

### 2.1 Reuse directly (port/adapt the function, not the physical store)

| source asset | exact reusable surface | V29 target | required adaptation | decision |
|---|---|---|---|---|
| `v24/sql/48_session.sql`, `v24/kernel/m2_migration.sql` | advisory-lock order (`session` lock then global lock), replay/conflict check before domain write, session binding insert/update, terminal steer transaction shape (successor + binding generation + current-run switch) | `v29/runtime/schema_v1.sql` step 9 | replace `session_commands` with `v29_cordis.requests`; replace `v24.start/steer` calls with the G4 run/successor SQL helpers; add `SuccessorReadiness.ready` recheck before terminal successor | **port** |
| `v24/sql/47_verbs.sql` | `poll` / `wait_check` read shape and wake classification (`terminal`, `interaction`, `epoch`, `event`, `none`) | G4 `session_poll` / `session_wait` | `events.global_seq` + V29 snapshot/cursor shape; no V24 revision-only cursor; wake is computed from the same authoritative snapshot | **adapt** |
| `v24/sql/43_loop.sql` and its V29 port in `v29/cordis/schema_v2.sql` | run/model/tool settlement, receipt validation, batch reducer, unknown-debt projection, `run_progress` | existing `v29_cordis.advance`, `run_delta`, `run_settle_facts`, `run_successors`, `reduce_chat_tool` | none; G4 calls the frozen G2 writer and must not duplicate the loop | **reuse as-is** |
| `v27/session/models.py` | closed six-verb value/response/error/wake types, canonical JSON, exact-Unicode session-id helper | `v29/runtime/session.py` | V29 `v29-session-api/v1` field set; session id name bytes become `canonical_json([principal, client_session_key])` per design §9.1 | **port** |
| `v27/session/api.py` | `evaluate_cursor`, `advance_cursor`, `construct_cursor`, timeout envelope, 64-event window cap | `v29/runtime/session.py` | use V29 authoritative snapshot/cursor evidence; no local notification as authority | **port** |
| `v27/runtime/terminal_barrier.py` | ordered barrier state machine, identical staged-delta retry, `publication_pending` / `teardown_uncertain` outcomes | `v29/runtime/barrier.py` | replace in-memory `_states` with `successor_readiness` rows + `barrier` effects; each stage is a separate transaction; G2/G3 event `dispatch` is not a barrier stage | **adapt** |
| `v29/exec/seam.py::V25_OUTCOME_MAPPING` | V25/G3 outcome vocabulary (`responded_ok`, `responded_error`, `known_not_sent`, `send_uncertain`) | `v29/runtime/gateway.py` | import the constant; map to G2 model/tool receipt/unknown settlement; no second outcome vocabulary | **reuse as-is** |

### 2.2 Reuse the pattern, not the old adapter

| source asset | reusable pattern | V29 target | what is rejected |
|---|---|---|---|
| `v27/providers/base.py`, `v27/providers/gateway.py` | provider/gateway method shape, capability flags, execution disposition, cleanup/residual debt | `v29/runtime/gateway.py` | V27 `LegacyProviderContract`/V24 adapter imports are not a V29 production bridge |
| `v27/runtime/worker.py` | owner-thread discipline, capture→send→settle order, sender exception becomes conservative `send_uncertain`, no automatic resend, delivery projection | `v29/runtime/worker.py` | importing `v27.adapters.v24_*` or `v27.providers.fake.FakeModelAdapter` (it depends on `v15`/`v24`); no HostDB or provider socket |
| `v27/runtime/delivery.py`, `incarnation.py`, `attempt.py`, `start_stop_fence.py` | accepted/not-dispatched/uncertain projection, incarnation identity, monotonic attempt/fence view | worker/session helper state | no process-local attempt state may replace Cordis effect status; no durable authority lives here |
| `v27/providers/fake.py` | scripted fake model/tool fixture style | `v29/tests/test_agent_loop.py`, `test_terminal_barrier.py` | do not import the V27 fake adapter; V29 gate uses a local deterministic fake with zero network |
| `v25/core`, `v25/process`, `v25/owner` through G3's `v29/exec/**` | V25 execution outcome, permit/fence/unknown semantics, evidence-before-settle, owner IDLE boundary | G4 gateway integration boundary | **do not re-vendor** V25 crates; G3 already owns them. G4 does not add a Python provider spawner or a second ledger |
| `v26/w2`, `v26/w4`, `v26/w6`, `v26/w7`, `v26/w8` | crash/unknown/transaction-boundary test ideas only | none in G4 implementation | V26 is a spike for G5/G6/G8. Its pgrx/wasm/host-mediated code is not an Agent Run backend and must not enter G4 |

### 2.3 Reuse decisions that restrict G4 scope

- **V24 `48_loop.sql` interaction/pending-steer production is not ported.**
  It requires V24 run columns and V24 command kinds (`command_start`,
  `command_cancel`, `command_steer`, `command_respond`) that the frozen V29 G2
  kernel deliberately does not have. Replacing `advance` or adding a second
  model settlement path would violate the single-writer rule. G4 therefore
  implements the public six verbs and a G4 `runs.interaction`/respond path, but
  does **not** claim model-originated `waiting_interaction` production or
  background pending-steer consumption. Active `steer` is accepted through the
  V24-compatible `runs.pending_steer` value and terminal successor steering is
  fully supported.
- **V24 physical tables and V24 `session_commands` are not copied.** V29
  `v29_cordis.requests` remains the one command receipt store; G4 uses its
  existing `request_canonical_bytes`/`response_envelope` columns. Pending
  request-history reconciliation is not part of the G4 hard gate and is not
  claimed; no second receipt store or child receipt table is introduced.
- **V27 adapters and offline translators are not production bridges.** In
  particular `v27/adapters/v24_*`, `v27/providers/v25_executor.py`, and
  `v27/providers/v26_executor.py` would bypass V29 Cordis authority and are
  rejected.
- **G4 does not create a second V25 or V26 runtime.** `gateway.py` is a
  V27-shaped gateway contract with a deterministic fake for the gate and a
  narrow V25 outcome mapping; real provider/process execution remains G3's
  V25 native path, and no live provider IO is claimed in G4.
- **V27's process-local terminal barrier is only a semantic source.** The
  ordered stages and retry behavior are reused, but the durable authority is
  V29 `successor_readiness` + `barrier` effects. A process-local barrier cannot
  be the G4 authority.

This is a port/adaptation plan, not a green-field design. G4 forbids copying
V24/V27 physical tables, local projections as authority, or V24/V27 production
bridges. Every new line in G4 has to answer one of: (a) adapted from the
source named above, (b) a V29-only additive authority required by the G4 hard
gate, or (c) a conversion/wiring line between the two.

## 3. Frozen G4 decisions

### 3.1 Migration and profile

- New version: **9** (`0009_runtime_agent_run`), domain `runtime`, file
  `v29/runtime/schema_v1.sql`, explicit dependency edge `(5, 7, 8)`.
- Profile `g4` requires `(1, 2, 3, 4, 5, 7, 8, 9)`; version 6 stays the
  unmarked wasm hole.
- G1/G2/G3 profiles keep their existing version sets and digests. `accept`
  profiles are not widened.
- Step 9 has a guarded manifest (`v29/runtime/guarded_ddl_manifest.json`) bound
  to its exact bytes, function inventory, replaced G1 stubs, and table list.
- **Boundary note (planned deviation D-G4-01):** the design's G4 file set names
  only `v29/runtime/schema_v1.sql` as the SQL artifact, while V29 §10.4 says
  that file only carries `v29_obs` projection/outbox tables. G4 must add
  authoritative session/barrier functions and the V24-compatible additive
  `runs` columns somewhere. This plan keeps all G4 DDL in that single step-9
  file, under `v29_cordis`, owned by `v29_cordis_executor`; it creates **no
  new `v29_cordis` table**, no second session schema, and no second receipt
  store. The deviation, exact object list, and rejected alternative (a second
  G4 SQL file outside the declared target set) are recorded in the G4
  deviation ledger.

### 3.2 Public session contract (v1)

Public request bytes are canonical JSON:

```json
{"v": 1, "method": "start|poll|wait|cancel|steer|respond", "payload": {...}}
```

The principal is always derived from `session_user`, never from the payload.
The payload closed sets are:

- `start`: `request_key`, `session_id`, `client_session_key`, `input`,
  `budget` (`{"steps": 1..64}`), `catalog` (`{"owner_fiber_id": uuid}`);
- `poll`: `session_id`, optional `cursor`;
- `wait`: `session_id`, `cursor`, `timeout_ms` (0..300000);
- `cancel` / `steer` / `respond`: `request_key`, `session_id`,
  `expected_run_id`, `expected_generation`, plus the verb-specific fields
  from design §9.1 (`instruction`, `successor_input`, `successor_budget`,
  `interaction_id`, `response`).

`session_id` is derived in `v29/runtime/session.py` as
`UUIDv5(NAMESPACE_URL, canonical_json([principal, client_session_key]))`; the
exact Unicode strings are used without normalization. The SQL authority
validates uniqueness and the `(principal, client_session_key)` binding, not a
second derivation formula.

Response envelopes use the frozen §9.1 fields and the six-value disposition
set (`committed|replay|conflict|stale|invalid|unknown`). `ok/error` is
consistent, `error` is null on success, unknown codes are rejected, and no
prompt/content/reasoning/key/DSN is emitted. Snapshots use:

```text
status / scope_id / driving_generation / waiting_interaction_id / digest
digest = SHA-256("v29.snapshot.v1\0" || canonical_json(snapshot_without_digest))
```

Writes use the existing `v29_cordis.requests` row for principal-scoped
replay/conflict, exactly as V24's session wrapper used `session_commands`
before the inner command. There is no second command receipt table. Session
read verbs are read-only; only the Cordis command executor writes authority
facts. The G4 session SQL is a port of V24 `48_session.sql`'s outer wrapper
(lock order, replay-before-domain-write, binding update, terminal successor
transaction) with V29 bytea envelopes and the frozen G2 run helpers.

### 3.3 Cursor and wait authority

The public cursor keeps the V27/V29 field set. `after_event_seq` is the
authoritative `v29_cordis.events.global_seq` offset; `after_revision` is the
authority run revision, not a projection scan. Notification/pending-wake state
never advances the cursor. A page advances to the last delivered event's
`global_seq`; only an empty page may advance to the same-snapshot event
high-water mark. Cross-run/binding returns `stale/redirected`; an
incarnation/registration/epoch mismatch returns `stale/cursor_stale`.

### 3.4 Barrier vs Cordis event five modes (closed boundary)

| concept | owner | closed vocabulary | what it means | what it must not do |
|---|---|---|---|---|
| Cordis event mode | G2 event kernel | `emit`, `parallel`, `serial`, `bail`, `waterfall` | listener dispatch/child creation and aggregation on `fiber.activated` | create terminal publication, seal a run, or stand in for a tool batch result |
| tool batch | G2 run loop | model `tool_calls` siblings; terminal effects | wait for all sibling terminal receipts; unknown stops success continuation | inherit `emit`'s “do not wait” rule, or use event fan-out as the model tool result |
| terminal barrier | G4 | `drain`, `recheck`, `assemble`, `publish`, `teardown`, `ready_for_successor` | ordered durable `successor_readiness` stages + `barrier` effects for a terminal run | be an event mode, create listener children, or advance terminal state by notification |

The G2 event gate is re-run in the G4 regression. G4 adds a static disjointness
check and a live assertion that a terminal run's barrier stages do not create
`dispatch`/listener children and that `dispatch_fold` is not called for a tool
batch result.

### 3.5 Barrier durability

- Stages commit in the fixed order above. Each stage has one durable
  `successor_readiness` row and one preceding `effects` row of kind `barrier`.
- Stage input digest, stage receipt digest, terminal snapshot digest, and
  barrier digest use the exact domain prefixes in design §9.1:
  `v29.barrier-input.v1`, `v29.barrier-stage.v1`, `v29.snapshot.v1`,
  `v29.barrier.v1`.
- `debt_ids` freeze at `ready_for_successor` in sorted UUID text order.
  Subsequent debt changes do not rewrite a published terminal/digest.
- The existing `successor_readiness` row for `(run_id,
  ready_for_successor)` plus `runs.terminal_digest` is the publication witness
  (V29 already owns this table). There is no second terminal-publication table;
  a same-digest replay is a no-op and a different digest is a conflict.
- A blocking debt prevents `ready=true` and successor creation. A cleanup or
  delivery debt that does not block the terminal may remain recorded; it does
  not turn a terminal into a success.
- Terminal steer checks `successor_readiness.ready=true` inside the same run
  lock/authority transaction as the successor insert, binding-generation
  increment, current-run switch, and request receipt; it never trusts a
  lock-outside read.

### 3.6 Minimal G4 authority objects

Step 9 adds **no new `v29_cordis` table** and no second authority store. It
reuses the existing `session_bindings`, `requests`, `successor_readiness`,
`runs`, `effects`, `events`, `pins`, and `debts`, and adds only the
V24-compatible additive `runs` columns:

- `input jsonb` — the session run input (V29 has no separate run-start
  payload column);
- `epoch_no`, `registration_generation`, `revision` — the exact V24 column
  names and monotonic cursor evidence, owned by `v29_cordis`, not `v29_obs`;
- `interaction jsonb` — V24-compatible waiting-interaction value;
- `pending_steer jsonb` — V24-compatible active-steer value.

It adds a G4-only run revision trigger and a terminal-result immutability
trigger, plus G4 session/barrier SQL functions owned by
`v29_cordis_executor`, with explicit grants only to `v29_runtime` (worker) and
the existing operator grant boundary. The exact names/signatures are frozen in
the guarded manifest before apply; unlisted objects or stub replacements fail
closed.

### 3.7 Required G1 probe maintenance (planned D-G4-02)

The frozen G1 profile still loads exactly versions `1..5` with the same
digests, but two G1 checks used version 9 as an "unknown version" probe:
`v29/tests/test_contracts.py` and the G1 negative matrix in
`v29/migrations.py`.  Now that G4 registers version 9, those probes move to
unregistered version 10.  The same G4 edit changes the G1 static assertion
that later-gate runtime files must not exist into the semantic assertion that
version 9 must not be loaded by the G1 profile; `v29/wasm` remains absent.
These are test/profile maintenance edits, not a change to G1 schema, vectors,
receipt format or `execution_sha256`.  They are recorded as D-G4-02 in the G4
deviation ledger.

## 4. Stages and exclusive file sets

Each stage ends only when its own gate and the full G3 regression gate are
green. The G3 regression is run as:

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

### G4-S0 — Deep plan and baseline

Exclusive files:

- Create `docs/designs/v29-g4-agent-run-deep-plan-2026-12-20.md`.

Acceptance:

```bash
test -s docs/designs/v29-g4-agent-run-deep-plan-2026-12-20.md
python3 docs/designs/v29-g0/validate_g0_artifacts.py
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

The baseline command must print the 15/15 aggregate and full G3 green output
before any implementation commit.

### G4-S1 — Migration 9, session contract, and vertical loop

Exclusive files:

- Create `v29/runtime/schema_v1.sql`
- Create `v29/runtime/migrations.py`
- Create `v29/runtime/guarded_ddl_manifest.json`
- Create `v29/tests/test_agent_loop.py`
- Modify `v29/runtime/session.py`
- Modify `v29/runtime/worker.py`
- Modify `v29/runtime/gateway.py`
- Modify `v29/migrations.py` (only version 9/profile `g4`/guard admission and
  the G1 probe maintenance recorded below)
- Modify `v29/tests/test_session.py` (G4 runtime structural profile; no
  database/provider/network import or connection shape)
- Modify `v29/tests/test_contracts.py` (only its G1 unknown-version probe moves
  from now-registered 9 to unregistered 10; expected G1 values are unchanged)

Acceptance:

```bash
.venv/bin/python v29/tests/test_agent_loop.py
.venv/bin/python v29/tests/test_agent_loop.py --live
.venv/bin/python v29/tests/test_session.py
.venv/bin/python v29/tests/test_session.py --profile g1-r
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

Live vectors in S1 cover start → model → tool batch → model → terminal, replay/
conflict, poll/wait cursor, unknown tool → blocked_unknown, and the
`terminal_success` / `terminal_failure` / `budget_exhausted` outcomes.

### G4-S2 — Persistent terminal barrier and blocked-unknown closure

Exclusive files:

- Create `v29/runtime/barrier.py`
- Create `v29/tests/test_terminal_barrier.py`
- Modify `v29/runtime/worker.py` (barrier composition)
- Modify `v29/runtime/session.py` (terminal steer boundary)
- Modify `v29/runtime/schema_v1.sql` / guard manifest / migration module if the
  stage-1 step-9 interface must be completed; any edit must re-bind the exact
  step digest and re-run the S1 gate.

Acceptance:

```bash
.venv/bin/python v29/tests/test_terminal_barrier.py
.venv/bin/python v29/tests/test_terminal_barrier.py --live
.venv/bin/python v29/tests/test_agent_loop.py --live
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

Live vectors in S2 cover all six barrier stages, digest recomputation, replay,
blocking debt before `ready_for_successor`, `teardown_uncertain` resolution or
refusal, terminal steer refusal before readiness, and exactly one successor +
binding-generation switch after readiness. The blocked-unknown/terminal-blocked
matrix is completed here.

### G4-S3 — Closeout artifacts and final double run

Exclusive files:

- Create `docs/reviews/v29-g4-conformance-matrix.md`
- Create `docs/reviews/v29-g4-deviation-ledger.md`
- Modify `v29/README.md`
- Modify G4 tests only if a closeout finding requires a fix (same gate rerun).

Acceptance:

```bash
.venv/bin/python v29/tests/test_agent_loop.py
.venv/bin/python v29/tests/test_agent_loop.py --live
.venv/bin/python v29/tests/test_terminal_barrier.py
.venv/bin/python v29/tests/test_terminal_barrier.py --live
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

The matrix must state the G3 baseline with the D-G3-01 general-purpose
`LedgerPort` qualifier and must not claim wasm, live provider IO, or G5–G8.
The final commit is made only after both gates are green and is pushed
according to the repository path-by-path rule.

## 5. Acceptance vector map

| id | stage | proof |
|---|---|---|
| G4-AL-001 | S1 | `start` creates one session binding, one run, run pins, and one first model effect in one authority transaction; deterministic session id and exact replay |
| G4-AL-002 | S1 | `advance` drives model → tool batch → model continuation; every sibling terminal before continuation; tool result is a pinned tool envelope, not event fan-out |
| G4-AL-003 | S1 | final, model failure, and budget exhaustion produce the correct terminal status and run result |
| G4-AL-004 | S1 | unknown tool/model child creates open debt, stops the run at `blocked_unknown`, and never returns a fabricated success |
| G4-AL-005 | S1 | poll/wait cursor: 64-event window, empty-page watermark advance, notification not advancing, cross-run redirected, stale epoch | 
| G4-AL-006 | S1 | canonical request replay/conflict and write-response `delivery` classification |
| G4-TB-001 | S2 | six ordered barrier stages and digest recomputation |
| G4-TB-002 | S2 | resume from the last committed stage; replay writes no second stage/effect |
| G4-TB-003 | S2 | blocking debt blocks `ready_for_successor` and successor creation; later debt changes do not rewrite terminal digest |
| G4-TB-004 | S2 | terminal steer before readiness is stale/zero-write; after readiness creates exactly one successor and switches binding generation in one transaction |
| G4-TB-005 | S2 | cancellation, `blocked_unknown` → explicit `terminal_blocked` via debt resolution, and terminal publication immutability |
| G4-TB-006 | S2 | event five modes are disjoint from barrier/tool-batch semantics; no event fan-out becomes a tool result |
| G4-CL-001 | S3 | matrix/ledger/README name every non-claim and the D-G3-01 qualifier; both final gates green; frozen artifacts unchanged |

## 6. Error, atomicity, and security invariants

- Invalid/pre-identity requests are zero-write and write no receipt.
- Replay occurs before lease/terminal checks; same principal/key/canonical
  payload returns the stored response as `replay`; different payload is
  `conflict`.
- A committed command and its receipt are one transaction. A deterministic
  durable failure that commits still writes its receipt; a zero-write
  invalid/conflict does not.
- External IO never runs inside a database transaction. The Python runtime
  claims, releases the transaction, calls the injected fake gateway, then
  settles in a new short transaction.
- The only psycopg2 import remains `v29/migrations.py`; tests obtain scratch
  connections through `ScratchCluster.connect`.
- Runtime modules contain no socket/network/provider/process imports and never
  connect to PostgreSQL. Gateway modules never spawn.
- The terminal digest and barrier digest are immutable after publication;
  debt resolution appends evidence and never rewrites a terminal.
- No public report contains prompts, model content, reasoning, keys, DSNs,
  socket paths, or credentials.

## 7. Rollback / boundary discipline

- G4 only adds version 9 and the `g4` profile; G1/G2/G3 version sets and
  migration digests remain unchanged.
- If step 9 fails apply/replay/guard validation, the submit transaction rolls
  back and no marker is written; no retry with a different version or runner.
- If a G4 object needs a change after review, it is a new additive migration,
  not a rewrite of a frozen file or a silent edit of an applied step.
- Any discovery that conflicts with a frozen contract stops the stage and is
  recorded in the G4 deviation ledger; it is not resolved by widening a guard
  allowlist or changing a historical gate.


## 8. Final execution note

The final tree delivers G4 S0–S2 with the gates recorded in
`docs/reviews/v29-g4-conformance-matrix.md`. The measured final G4 gates are:
`test_agent_loop.py` 21 static / 102 live cases and
`test_terminal_barrier.py` 9 static / 43 live cases; the full G3 regression
remains 22 gates / 632 cases with its 15-item aggregate green. The plan's
original stage file sets were adjusted only for the G1 version-probe
maintenance (D-G4-02) and the necessary G4 test additions; the substantive
scope limits are recorded as D-G4-01 and D-G4-03 through D-G4-08 in the G4
deviation ledger. G4 did not rewrite a frozen G3 artifact. Concurrent independent-review commits
`3f04df8` and `6650f97` changed G3 deviation/status documents and native custody
metadata after the G4 baseline; those commits are recorded here rather than
silently treated as a closed G3.
