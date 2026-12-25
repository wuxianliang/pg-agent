---
id: v29-g2-driver-core-v2
revision: 2
status: implemented-for-M4-validation
date: 2026-12-25
supersedes: port_protocols.driver_port (scoped mapping only)
---

# V29 G2 Driver Core v2

## 1. Authority and scoped supersession

This revision implements the M4 contract in
`docs/plans/v29-g2-closure-deep-plan-2026-12-25.md` §3. It does **not** declare
the original v1 `port_protocols.driver_port` criterion unconditionally passed,
and it does not erase its evidence or outstanding obligations. The v1 text and
M1/M2 evidence remain historical authorities. The only replacement is the
following explicit claim map:

| v1 claim | v2 sub-claim | Supersession behavior |
|---|---|---|
| `port_protocols.driver_port` | `driver_v2.prepare_claim` | Replace only the Driver claim/prepare portion with the bounded g4v2 model/tool capability and refusal matrix below. |
| `port_protocols.driver_port` | `driver_v2.prepare_recovery` | Replace only recovery handoff with a projection-only typed reference and GC-08 revalidation; never infer sendability from a receipt join. |
| `port_protocols.driver_port` | `driver_v2.finish_legacy` | Replace only the explicitly opted-in legacy/no-V25 typed-result lane. This is not the default production send path or a V25 permit. |
| `port_protocols.driver_port` | `driver_v2.boundary` | Replace only transaction/connection, rollback, commit-unknown, competition, and restart boundaries. `refresh` is outside all four Protocol methods. |

All v1 obligation/evidence rows not named by this map are untouched. M2
`prepare` and `finish` remain **partial** under D-M2-01 and D-M2-02. In
particular, production V25 durable-result finish, descriptor/permit/owner
wiring, projection-only finish, provider send, and `known_not_sent` projection
are not granted by this revision. A future complete production Driver requires
a separately versioned descriptor/permit/owner contract and its own positive
matrix. The six integrated park rows and the G2 integrated denominator are not
changed here.

`v29/cordis/ports.py` signatures are unchanged. No DDL, GRANT, RLS, reducer,
receipt schema, or generic SQL port is added. The trusted composition root must
not enable `legacy_finish` for a run with a V25 projection owner; absence of
that isolation remains a configuration error, not authorization to mix lanes.

## 2. `driver_v2.prepare_claim`

The only positive capability is the existing g4v2/step-12
`SqlCordisDriverPort.prepare({run_id})` path for `model_call` and `tool_call`.
The fixed runtime LOGIN and independent readonly observer are verified by the
adapter. The selected effect must belong to the caller's current session
binding, with a running, non-cancelled run and no external obligation. Under
the same `(24,1)` transaction advisory lock used by the writer, the adapter
rereads that exact target and invokes `advance_v2` once with the frozen v1
claim envelope.

A valid result is committed before `prepared` is returned. It contains a
process-local, owner-thread-bound, one-use opaque handle and typed
`GatewayDispatch`; it is not a provider-send receipt or V25 permit. Valid
`no_work`, `refused`, and (static-injected only) `deferred` replies carry no
handle. Descriptor-bearing `execution` claims are `unsupported` and roll back
because the legacy typed dispatch cannot losslessly represent them. Two
connections competing for one target have exactly one prepared winner.

Required negative cells are part of the claim, not optional documentation:
foreign and missing runs have identical `no_work` shape; cancelled/terminal
runs do not dispatch; ready-with-obligation does not redispatch; ambiguous
rows fail closed; expired claimed work is not reclaimed; g4 without migration
12 does not downgrade; and no real provider/network callback is made. Other
effect kinds and descriptor/V25 production handoff are excluded.

## 3. `driver_v2.prepare_recovery`

A claimed model/tool effect joined to durable V25 obligation/settlement facts
produces only `projection_only` with a typed `ProjectionRecovery` reference
(run/effect/kind/authoritative token). It has no dispatch, input/context,
legacy handle, or send capability. Missing, foreign, duplicate, or ambiguous
facts fail closed and never fall back to a fresh send.

The join is only a candidate selector. The existing GC-08
`SettlementProjectionWriter.project_effect` remains the production projection
authority and must independently revalidate the complete durable evidence.
`advance_v2` `not_sent` is a terminal projection outcome, not a failure and not
proof that arbitrary legacy `finish` may settle. A `ProjectionRecovery` passed
to `finish` is `invalid_handle`.

## 4. `driver_v2.finish_legacy`

This lane is available only when the trusted composition root explicitly sets
`legacy_finish=True` for a legacy/no-V25 run. Default construction refuses
`finish` as `unsupported`; a projection-owned run and the legacy writer are
mutually exclusive. Input is exactly `{handle,result}` with a real
`ExecutionResult`, bound to bridge instance, thread, run, effect, kind,
attempt/fence/owner, and one-use registry state. Dict tokens/results, arbitrary
envelopes, copied/constructed/foreign/stale/consumed handles, and
projection-only references are rejected. A new bridge/connection registry
after restart does not restore a sendable handle.

The only settlement mappings are `responded_ok -> success`,
`responded_error -> failure`, and `send_uncertain -> unknown`, with strict
model/tool payload shapes. `known_not_sent` returns `unsupported`, executes no
settlement SQL, leaves the effect claimed with zero settlement, and consumes
the handle; it cannot be converted into failure or reused for another result.

### 4.1 Mandatory precommit reply/state equality

After `advance_v2` (or the frozen `advance` it delegates to) and **before
commit**, `finish` executes fixed SELECT-only rereads on the same writer
connection and transaction. This is neither a postcommit assertion nor a
test-only adapter. The existing reply parser and closed-union validator remain
in force.

The reread covers:

1. the protected target effect and run: identity, kind, input/digest, exact
   stored outcome/digest, expected terminal status, attempt/fence, cleared
   claim/lease, settlement marker, request actor, run state/budget/result and
   owner identity;
2. the complete ordered child-effect set: parent/ordinal/kind/status/run/
   fiber/episode/input/digest/request actor, deterministic successor UUID, and
   exact ordered `emitted` list; and
3. the frozen coeffect snapshot: run pins, contributions, provider episode
   epoch, owner committed view, contract/descriptor digests and the pin refs in
   target and successor inputs.

The normalized v1 reply must match those facts field by field:
`v`, `disposition`, `effect_id`, ordered `emitted`, `revision`, and `claim`,
with no `input`, `execution`, `ready_effects`, or `reason` on this model/tool
path. Because the locked pre-write target was `claimed`, a newly terminal row
is a first `committed` transition. A substituted `replay`, changed revision,
invented/omitted/reordered/duplicate successor, wrong outcome/status, or an
error reply after real writes mismatches and raises `invalid_reply`. The
existing exception path rolls back; no `settled` is returned. A genuine error
reply is committed as `refused` only after the reread proves the exact claimed
row is still unsettled and no successor was written.

The required live mutation replaces only the bytea returned after real
`advance_v2`: an invented `emitted` UUID must roll back the actual settlement,
its run/event changes, and its real child. The reverse control proves that the
unmodified genuine reply commits and its `emitted` list equals the persisted
child IDs.

## 5. `driver_v2.boundary`

Writer and observer must be IDLE on entry and on every successful exit. A busy
caller transaction is rejected without rollback, takeover, or retry. Typed
fake callbacks execute only after both connections are IDLE. No production
path performs provider/network IO inside a database transaction.

Every precommit validation failure rolls back. Commit uncertainty discards the
writer and quarantines the run for that bridge; it never automatically
reclaims, settles, sends, or replays. An independent observer must distinguish
both real cases: connection loss before commit leaves the original claim with
no successor/event, while ACK loss after commit exposes exactly one settled
effect/outcome and its real successor/event. Observation does not upgrade the
original attempt from `commit_unknown` to success. Two-connection one-winner
and restart/no-old-handle cells are mandatory.

`refresh` remains outside the four v2 sub-claims and outside the four port
Protocols. Existing `CordisSqlDriver.refresh` and GC-08 wiring are not replaced.

## 6. Gate and evidence contract

`v29/tests/test_g2_driver_core_v2.py` runs static assertions without `--live`
and static plus live assertions with `--live`. Live uses disposable PostgreSQL
18.4 through `v29/tests/cordis_b5_fixture.py`, the real g4v2 migration chain,
actual runtime/readonly LOGINs, and fake typed callbacks only. It emits exactly
one marker per sub-claim after all its static and requested live cells pass:

```text
[lane] driver_v2.prepare_claim pass
[lane] driver_v2.prepare_recovery pass
[lane] driver_v2.finish_legacy pass
[lane] driver_v2.boundary pass
```

Static/live assertion counts are printed independently. The live terminal is
`[passed] g2-driver-core-v2; live=yes; lanes=4; cleanup=pass`; static uses
`live=no` and `cleanup=not_applicable`. Missing cells, skipped cleanup, real
provider use, a test-only production branch, or a weakened assertion is not M4
pass evidence. The M2 baseline remains 128 static / 74 live assertions when
`v29/tests/test_m2_driver_port.py --live` is run separately; settlement
projection (130) and dispose recovery (37 static / 293 live) remain protective
regressions, not extra Driver sub-claims.
