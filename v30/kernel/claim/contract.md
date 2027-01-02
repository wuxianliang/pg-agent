# K1.3 · Started point claim v1

`0003_k1_claim.sql` grants only `claim_decision_v1(uuid,bigint,text)` as a runtime
entry point; its encoding/lineage helpers remain private to the NOLOGIN owner.
The versioned SQL return is `(status, code, result_frame)`. It is granted to evaluation, under
the NOLOGIN product owner with a fixed search path, no PUBLIC execution, and
current `session_user`/session binding verification. No effect/accept routine,
new product table or balance copy. Preflight needs the K1.2 start profile.
The installer captures PostgreSQL's system identifier and database OID once
as the local instance lineage (not an external backup/restore attestation).

## Deployment v1 and immutable input

The positive profile is the exact pinned synthetic `start/profiles/model.v1`
SHA, selected solely by the trusted K1.2 installed static registry and pin. It
authorizes an Ask(normal) for this **Started** fact only, no other operation;
the declared synthetic budget is 8 steps and 4096 tokens, with this offer
bounded to 1 step/1024 tokens. That is an explicit local K1.3 deployment value,
not a deduction from runner fuel or a real provider policy. The separately
registered `model-disabled.v1` fixes zero steps/tokens and no Ask. Any other
model profile rejects, not an implicit empty selection. Both require that the
registered initial input and actual policy remain pinned. A syntactically
accepted action is not an effect permission; K1.4 will revalidate it.

At first claim the SQL writer uses the already pinned Started fact, point
attributes, exact state bytes, independently fixed `K12I` input commitment,
and deployment values. No file or external I/O under the transaction. The
host must verify the actual policy and original input object (including its
pin digest) before the issued result is sent to a fresh real runner. A missing
byte object blocks evaluation and never synthesizes replacement input.

The existing canonical point-frame grammar is used without modification. This
card's origin is the admitted Started point (`fact_seq=1, reference=1`, empty
summary, `truncated=false`). The workspace and principal are actual bound
session UUIDs. The deadline is the absolute run deadline in Unix milliseconds;
remaining time is the database clock delta frozen only at first claim. This
bounded PG path covers nonnegative signed bigint values of the u64 wire
contract; out-of-range ABI integers are rejected, never truncated. Source
commitments are:

- Key 8: exact bundle pin digest from K1.2. Key 9: selected policy artifact SHA.
- Key 10: SHA256 of UTF-8 `pgagent:v30:policy-state:opaque:v1`; key 11 hashes
  the exact bytes at key 21. Key 13 is null at Started.
- Key 12: SHA256 of `K13F | 01 | fact_seq:i64be | producer_uuid | CBOR text kind |
  CBOR bstr private_frame`. Key 15: K1.2 `input_snapshot.input_digest`.
- Offer material: `K13O | 01 | id:u32be | op=00 | normal=00 | min_steps:u32be |
  token_ceiling:u64be | model_sha | input_snapshot_sha | deadline_ms:u64be |
  synthetic_visibility=01 | no_additional_approval=00`. The point-local ID is
  the first byte of SHA256(run UUID bytes followed by point bigint bytes),
  not a universal operation code. Key 14 hashes `K13L | 01 | n:u32be` followed
  by the exact offer material in order; key 20 is its WIT projection. The
  empty catalog is encoded as an empty array, never a fabricated fallback.
- Key 17 hashes `K13B | 01 | steps:u32be | tokens:u64be | time_ms:u64be |
  model_sha`; key 18 is its triple. Key 19 projects the committed Started fact.

The writer computes the complete canonical frame before committing any half,
and simultaneously stores frame, external binding, immutable offer rows and
first try. Expected binding is `SHA256(ASCII(pgagent:v30:point.binding:v1) || NUL
|| original frame)`. A new try on the same still-eligible point reuses the
exact bytes; transient owner, try or fence values are not in this identity.

## Claim and pure-evaluation accounting

The request stored in `command_request` is `K13C | 01 | run_uuid | point:i64be`
under the existing principal/session/request key. An accepted reply is
`K13R | 01 | try:u8 | binding[32] | original frame`. It is issued once per
accepted command under the same transaction as the charge. An exact same-key
replay returns the original reply bytes as **replay**, not a new dispatch
permission. A key conflict, expired/consumed point, unknown deployment, or
corrupt internal invariant leaves business rows and counters unchanged.

`evaluation.charge_frame` is `K13E | 01 | try:u8 | binding[32] | accounting
profile SHA[32] | offers SHA[32] | fuel debit:u64be | wall_ms:u32be | fuel
before:u64be | fuel after:u64be`. Accounting profile SHA is SHA256 of
`K13D | 01 | exact K0 runner profile SHA | pinned model SHA`. Each try irrevocably
charges one call, 64,000,000 fuel with a 250ms runner limit, up to two calls
and 128,000,000 fuel. This sum of per-call ceilings does not extend the real
deadline and is not a model fee. No separate mutable budget copy, refund,
action reservation, acceptance, effect or state update. After SQL COMMIT has
been confirmed and the PG connection has closed, the trusted host calls the
native dispatch seam only on an accepted new result. The trusted host owns the
mapping of the real SQL status and observed COMMIT/released connection into the
native packet; the subprocess cannot prove those observations independently.
K1.5 will take over this same boundary, not create a second evaluation authority.
The native port compares expected pin graph to key 8, verifies the actual policy
against key 9 through the existing K0 runner, and checks key 15 against
`SHA256(K12I | 01 | SHA256(actual_input))` before calculation. Never substitute
the raw object digest for key 15. A lost reply, crash or invalid object does
not return the already charged try or dispatch a replay.
