# V30 PostgreSQL migrations

## 0001 · K1.1 Schema and writer boundary

Apply `0001_k1_schema.sql` exactly once in one explicit transaction against the
**dedicated** product database, using the trusted installation identity, after
installing the pinned `pgagent_blood` extension separately. The migration does
not install the extension. It checks PostgreSQL 18.4 and that the exact C
function is a member of the installed extension, not just that its name exists.
The overlay and libpq bytes are verified before launch by the gate; the
catalog check does not replace deployed artifact verification. The installer is
not a runtime login. For a second database in a fresh cluster, install before
provisioning runtime memberships; partial, active or privilege-drifted role
sets are rejected. Direct database CREATE/TEMP grants, grants in `public`,
and widened owner default ACLs in the target database are installation errors,
not authority to silently adopt an existing role.
Do not edit an applied migration. Append migrations with unique increasing
numbers and a card identifier; do not skip a failed migration.

`pgagent_v30_owner` is a NOLOGIN, non-superuser owner. The five NOLOGIN role
groups below have schema USAGE. The runtime provisioning boundary may grant the
intended group to a restricted login, never owner or ADMIN OPTION. No group
gets direct table or sequence access, schema CREATE, TEMP, or extension
function access. PUBLIC is revoked on the database, common and product schema,
product tables, and the owner's global default function privileges. No runtime
caller is authorized to modify a session binding. The K1.2 start contract takes
an **already admitted** session ID: the trusted launcher provisions the session
and its binding from a verified local identity and workspace, before enabling
the command login. `start_v1` must resolve the principal from that binding and
fail closed for missing/inactive sessions; it must not infer or register a
principal from the submitted frame. K1.1 has no runtime enrollment API. The read-only group can
select only `public_stream_v1` (`run_id`, `stream_epoch`, `seq`, `public_frame`),
which checks the actual login's name and OID via `session_user`, active session
and trusted principal binding; a GUC, claim or cursor is not authority.

The schema uses a deferred same-run FK from each run to its required static
pin: a successful INSERT is not sufficient without successful COMMIT. Offers
and the snapshot are per point, not per try. Session, run fact and public stream
heads are `sessions.record_hi`, `runs.fact_hi` and `stream_head.hi`. Lock the
session before the run when writing session history. Allocate positions from the
locked heads in the same short transaction as the linked records, control
changes and required entries. Do not use sequences, clocks, or a separate
ledger; a private change consumes no public position. A finite run deadline is
mandatory; K1.3 enforces it, and K1.4 adds typed budget accounting by additive
migration rather than treating opaque frames as authority. Only a known result
can back a receipt. A later confirmed result can be appended alongside an
unknown observation without overwriting it; this is a storage constraint, not
an implementation of a K2 reconciliation path.

## Registered future ABI (not installed by 0001)

All signatures below are in `pgagent_v30`. The planned result is one row
`(status text, code text, result_frame bytea)` with optional code/frame.
SQL states for business replies are `accepted`, `replay`, `rejected`, and
`conflict` in the status field; `in_doubt` is a client condition, not a server
result. Caller-provided identifiers, reference bytes and CAS conditions do not
confer permission. Replays first verify current authority; a replayed boundary
cannot grant a second permit. Byte frames are checked against the corresponding
versioned contract rather than using JSONB output as canonical bytes.

| Planned signature | EXECUTE group at implementation | Card |
| --- | --- | --- |
| `start_v1(session_id uuid, request_key text, request_frame bytea)` | `pgagent_v30_command` | K1.2: pin and create the first point, not an effect |
| `claim_decision_v1(run_id uuid, point_no bigint, request_key text)` | `pgagent_v30_evaluation` | K1.3: freeze once and account for tries |
| `accept_v1(run_id uuid, point_no bigint, try_no integer, revision bigint, binding bytea, loaded_policy_digest bytea, offer_id bigint, next_state bytea, request_key text)` | `pgagent_v30_evaluation` | K1.4: revalidate, reserve and advance once |
| `claim_effect_v1(run_id uuid, request_key text)` | `pgagent_v30_execution` | K1.5: claim is not authorization |
| `authorize_once_v1(effect_id uuid, attempt_no integer, owner_epoch bigint, fence bigint, request_ref bytea, request_key text)` | `pgagent_v30_execution` | K1.5: commit the exact send boundary before I/O |
| `record_outcome_v1(effect_id uuid, attempt_no integer, owner_epoch bigint, fence bigint, evidence_ref bytea, request_key text)` | `pgagent_v30_execution` | K1.6: record evidence or uncertainty |
| `settle_v1(effect_id uuid, attempt_no integer, owner_epoch bigint, fence bigint, request_key text)` | `pgagent_v30_execution` | K1.6: unique receipt, budget and batch barrier |

`pgagent_v30_recovery` receives no writer above. `pgagent_v30_readonly` only reads
the view. This migration creates **no callable product routines**: no stubs,
write grants, or tests in the product schema. A later writer is created as a
`SECURITY DEFINER` routine owned by the NOLOGIN `pgagent_v30_owner`. Fix
`search_path = pg_catalog, pg_temp`, fully qualify objects, explicitly revoke
PUBLIC EXECUTE and grant it only for the exact versioned signature and group, in
the same installation transaction. K1.4 introduces access to the native function only
for the trusted accept implementation. Waits, real owners, delegation,
fault injection into actual recovery, activation/replacement, and publication
catalogues are not implemented here.

## Offline gate

From the repository root, use the installed Python 3.11+ interpreter:

```sh
python3 -B v30/tests/k1/test_schema_writer.py \
  --pgembed-source <pinned-local-pgembed-checkout> \
  --native-install <verified-read-only-extension-overlay>
```

The gate owns two fresh isolated PG instances and always runs both rounds.
Product and test-only fixture databases are separate. Stable SQLSTATEs include
`42704` (extension absent), `55000` (extension/role contract drift), `42501`
(ungranted action), `42883` (future signature absent), and `23503` (missing or
cross-run pin). Product constraints and a confined fixture exercise committed
and rolled-back facts and control writes through separate observing connections.
The fixture neither implements nor qualifies the future business API. Reports
compare semantic rows and error codes, excluding random identifiers, paths and
credentials. Failure leaves private diagnostics and is never a pass.
