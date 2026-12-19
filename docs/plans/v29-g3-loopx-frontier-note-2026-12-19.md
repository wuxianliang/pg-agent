# G3 LoopX frontier note (2026-12-19)

Recorded while settling `G3-S0` under goal `v29-g3-execution`. This is a control-plane
observation, not a change to the G3 plan.

## Symptom

`loopx todo complete` for an authored, claimed todo returns:

```
reason_code: claim_execution_unavailable
error: The claim reference does not name this actor's managed task execution
error: the quota should-run receipt for this turn carries no settlement binding yet
```

## Measured behaviour

1. `todo add --claimed-by lead` creates a todo that is **born claimed**, so a later
   `todo claim` reports `changed: false` / `status: no_change` and records **no managed
   execution**. `todo complete` then has no execution to settle.
2. Releasing the lease (`task-lease release --idempotency-key … --expected-version …`)
   and re-claiming makes `claim` report `changed: true`, but `complete` still fails with
   `claim_execution_unavailable`.
3. `todo complete --turn-instance-id …` requires a matching `quota should-run` heartbeat
   receipt for the same turn, and that receipt only binds to the todo the guard itself
   recommends.
4. The guard's recommendation is **lexicographic by `todo_id`**, not by plan order and not
   by priority: with S0 at `P0` and every other stage demoted to `P3`, the guard still
   recommended `G3-S5` (`todo_11926f…` sorts before `todo_a9553c…`).
5. Pushing a non-frontier todo out of the frontier is not possible either: `todo update
   --status deferred` requires the todo's own lease execution proof (`actor_required` →
   `Todo update requires the current active lease execution proof`).

So a plan-ordered multi-item queue cannot be settled in plan order, and a todo that is not
the guard's recommendation cannot be settled at all.

## Working pattern this implies

**One open todo at a time.** Author the next stage only after the current one is settled.
The nine-stage decomposition then lives in the plan document and in the goal's archive,
while LoopX's live frontier is always exactly the stage being executed — which makes the
guard's recommendation unambiguous and settlement deterministic.

## Decision needed

Recreating the goal so the frontier can start as a single item is destructive (it removes
the current goal state), so it is held for explicit confirmation.

## Second finding: turn closeout needs two receipts

A stage settles cleanly only when, in one turn, the agent runs the guard, claims, does the
work, authors the successor, **writes state back** (`refresh-state`), and *then* completes
with the same `turn_instance_id`. Skipping the writeback leaves the turn owing
`durable_writeback_receipt` + `quota_spend_receipt`, and every later turn then replays that
recovery instead of binding itself:

```
an earlier Turn owes its closeout (turn_instance_id turn-s2-…, todo …, missing
durable_writeback_receipt, quota_spend_receipt), so the guard replays that recovery
instead of binding this turn
```

The engineering record (commits, gates, evidence) stays authoritative; the settlement is
bookkeeping that has to be repaired separately. Do not let it block stage progress.

**Working ritual per stage:** guard (with TI) → claim → work → commit → author successor →
`refresh-state --next-action …` → `todo complete --turn-instance-id TI`.

## Resolution: two working settlement paths

Measured, both confirmed live on S0–S4:

**Path A — bound turn (the normal one).** Run these in this exact order inside one stage:

```
quota should-run … --turn-instance-id TI          # binds the turn's receipt
todo claim … --claim-operation-id OP              # must report changed: true
<work, commit>
refresh-state … --turn-instance-id TI --delivery-outcome outcome_progress
quota spend-slot … --turn-instance-id TI --todo-id TODO --slots 1 --execute
todo complete … --turn-instance-id TI --claim-operation-id OP --evidence '…'
```

Then, and only then, author the successor todo. Authoring it earlier makes it the
frontier (the guard orders by `todo_id`), and the current stage can no longer bind a
turn.

**Path B — recovery closeout.** When a todo is already `done` but its turn still owes
receipts, or when the bound path refuses a stale claim:

```
todo complete … --recover-execution --evidence '…'      # omit --claim-operation-id
```

`--recover-execution` accepts only an *omitted* execution proof; passing a
`--claim-operation-id` with it is rejected.

**Clearing an owed turn** (the "earlier Turn owes its closeout" loop) needs both receipts
for that turn's own `turn_instance_id`:

```
refresh-state … --turn-instance-id OLD_TI --delivery-outcome outcome_progress
quota spend-slot … --turn-instance-id OLD_TI --todo-id TODO --slots 1 --execute
```

**Deferring a blocking successor** (when it sorts before the current stage):

```
todo update … --status deferred --recover-execution \
  --reason "…" --resume-when "todo_done:<current todo>"
```

Reopening it afterwards takes `--status open --recover-execution`.

`posterior` note: `refresh-state` with `--next-action` is rejected for a turn-scoped
writeback; drop the flag when closing an older turn.
