# V29 G3s contract note — plugin layer slot/phase shape

| item | value |
|---|---|
| gate segment | G3s (appended after G3; does not rewrite G2/G3 rows) |
| plan | `docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` |
| status | frozen for M1; implementation authority remains the user's direct request under the 2026-12-16 personal-governance reset |
| scope | host-side type layer, constructor validation, read-only projection; **zero DDL** |
| frozen kernel | `0007_cordis_kernel` / `guarded_ddl_manifest.json` unchanged |

This note freezes the D1–D7 decisions the M2–M4 code must implement. It is not a
gate result and does not claim that G4/G5/G7 have adopted the contract.

## D1 — phase closed set

```text
phase ∈ {driver, input, context, model, tools, gate, output}
```

The closed set has seven values. `prompt` is not in it and must be rejected as an
unknown phase. `phase` is a type label on a `kind='service'` contribution, not a
sixth `contributions.kind`; the five mechanism kinds (`service/listener/cell/
reservation/child`) stay unchanged. A manifest may export multiple phases through
multiple `provides` entries; there is no new manifest field. A phase is useful
only when it maps to a capability: v1 live registration allows only
`model → model_call` and `tools → tool_call`. `driver/input/context/gate/output`
are reserved vocabulary in M1–M4: static vocabulary and projection may name them,
but live slot registration must reject them until G4 freezes the corresponding
host contract capability. Workspace Manager, Compaction Scheduler, EventPublisher
and host-mediated interaction are not phases.

## D2 — slot key and realm

```text
logical slot key = 'slot:<phase>:<stack>'
stack            = ^[a-z][a-z0-9_-]{0,63}$
contribution row = kind='service', key='slot:<phase>:<stack>', realm='root'
pin key          = the same full logical slot key
```

The frozen `resolve()` matches `requires` keys against the full
`contributions.key`; it does not split phase into a realm. Phase and stack are
therefore both encoded in the key, and the default realm is `'root'`. The
`slot:` prefix is a reserved key space inside the root namespace. The Python host
constructor must reject any `realm_overrides` entry or scope `intercept` rule
whose key is in that prefix. Live validation must re-read the complete scope
ancestry and reject a non-root effective realm, any slot override/intercept
(including inherited ones), or an unreadable/closed/cyclic ancestry. Failure is
closed. Direct SQL or manually constructed envelopes remain outside this host
trust boundary.

A slot row must be `kind='service'`; a non-service row, an unknown phase, a
malformed key or a stack outside the grammar is not a legal slot row. No new
table, index, column or CHECK is added.

## D3 — static `requires` and pin binding

A consumer selects a stack by putting the complete slot key in `manifest.requires`.
Each selected key becomes its own activation pin and freezes the provider
contribution/episode/epoch/contract digest/descriptor. The host constructor must
reject one manifest that selects more than one `model` slot: the frozen
`run_bindings_valid()` requires exactly one `model_call` per run, so a named stack
does not increase that capacity. Different consumer fibers/episodes may select
`slot:model:main` and `slot:model:cheap` independently. A new pin may only resolve
from a currently active slot row; failure is explicit and must never fall back to
`main`, a default component, or the latest row. v1 does not implement aw's
per-hook/per-kind dynamic `uses` routing table; selection is static manifest
dependency.

## D4 — default components, remove and replace

A default component is an ordinary `service` contribution registered through the
normal install/activation path with `realm='root'`, key
`slot:<phase>:main`, `descriptor.capability` equal to the phase's capability and
`descriptor.builtin=true`. It receives the same pin, receipt, inverse and audit
coverage as any other contribution; there is no runtime bypass. The live fixture
covers only the already-executable `model` and `tools` phases.

`remove` stops new resolution and enters drain; it does not delete history,
bypass inverse, or release live pins. `replace` is a drain-and-cutover state
machine, not an in-place edit. The inverse belongs to the original provider
fiber/episode; an installer may orchestrate but must not execute inverse or
accept ownership of it. A multi-phase provider that loses one exported address
enters closing as a whole episode; its contributions are withdrawn and then
inversed/released in descending `seq` order. Only after the old row has
`released_at` may a new provider occupy the same key. v1 has no force-drain: if a
consumer keeps a live pin, replace remains pending. `prev_contribution_id` is not
a replace/upgrade channel in M1–M4; current activation/totality still requires
null. No claim is made that production default runtime artifacts exist after G3.

## D5 — one position-0 provider

v1 allows exactly one position-0 provider for a logical slot key. Middleware
stacking, positional ordering, owner/error propagation and the DDL they would
require are deferred to M5. aw's "same-kind import falls through to the next
position" has no v1 object and is not implemented.

## D6 — read-only `check` projection

```bash
uv run --frozen python -m v29.cli slots --profile g3
uv run --frozen python -m v29.cli slots --profile g3 --live
```

The default static mode prints the seven-value vocabulary, key grammar, reserved
prefix, profile/version rules and migration boundary without connecting to
PostgreSQL. `--live` reads `contributions/pins` and projects
`phase → stack → contribution@digest → builtin? → pin state`. Projection is pure
read and writes no authority.

## D7 — constraints forwarded to G5/G7

1. `fiber-core.wit` must map artifact-exported phases to the seven-value closed
   set; the manifest carrier remains `provides[].key`, not an `exports` field.
   Before G4 freezes a capability, reserved phases are static-only.
2. G5/G7 must not add a guest-imported `ask`/consent API. Human decisions use
   host-mediated interaction or operator approval; without a managed channel the
   result is deny.
3. `state/transcript/log` host service surfaces, if reserved later, are host
   import versions, not phases and not guest authority.

## Failure semantics and trust boundary

The host constructor rejects: unknown phase (including `prompt`), unknown
mechanism kind, malformed key/stack, capability mismatch, duplicate slot key,
multiple model slots, `uses`/`exports`/extra manifest top-level fields, and slot
realm override/intercept (SLOT-001/003A/010/011A/012A/013). Live checks fail closed
for reserved-phase live registration, inherited slot override/intercept, and
unknown ancestry (SLOT-011B/014). The kernel supplies the address conflict for a
second unreleased provider (SLOT-002), missing/withdrawn resolution (SLOT-004),
frozen-pin retention and pin-barrier drain (SLOT-005/009/009B).

Zero DDL means these are constructor/live-validation rules, not database
constraints. Direct SQL or a hand-built envelope can bypass them; no M1–M4 claim
implies SQL-enforced slot semantics. A future SQL-enforced layer requires an
additive migration and a new version/profile (M5).

## G3s path matrix (explicit; no G0/G2/G3 rewrite)

Create:

- `v29/cordis/slots.py`
- `v29/tests/test_cordis_slots.py`
- `docs/reviews/v29-g3s-contract-note.md`
- `docs/reviews/v29-g3s-conformance-matrix.md`
- `docs/reviews/v29-g3s-deviation-ledger.md`

Modify:

- `v29/cli.py`
- `v29/README.md`
- `docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md`
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`

Explicitly not modified:

- `v29/cordis/schema_v1.sql`, `v29/cordis/schema_v2.sql`,
  `v29/cordis/guarded_ddl_manifest.json`
- `v29/exec/**`, `v29/migrations.py`, migration catalog versions 1–8
- existing G2/G3 conformance matrices and deviation ledgers

The append-only gate boundary is G3s. If a later check finds a conflict with the
G0 freeze, the freeze/path matrix is corrected first and M2 does not begin.
