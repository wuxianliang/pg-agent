# K1.2 start protocol v1

This is separate from the frozen point frame and from WIT. IDs on the wire are
16 UUID bytes in RFC order; digests are 32 raw SHA-256 bytes. All multi-byte
lengths are unsigned big endian. A single short Unix connection sends one
request, shuts down its write side, and receives one response; each message is
prefixed by its four-byte payload length. The client never connects to PG.

- Client payload: `01 | op (01 start / 02 status) | session[16] | key_size[1] |
  key[1..64]`. Keys are ASCII `A-Z a-z 0-9 . _ -`. Start adds `profile[16] |
  mask[1] | input_size[4] | input[0..1048576]`; status has no suffix.
- Canonical business request R: `84 01 50 | profile[16] | 58 20 | input SHA[32] |
  mask[1]`, exactly 54 bytes. Reject non-shortest forms and extra bytes. Only R
  is persisted/comparable as the request, excluding host publication identity.
- Profile material: `K12P | 01 | (slot[1],sha[32])*6`. Its SHA prefix (16 bytes)
  is a selector, not a substitute for the full closure. Ordered slots 1–6 are
  selected policy Wasm, scripted model, readonly tool A, readonly tool B, WIT,
  and exact K0 golden manifest. Tool A/B permit bits 0/1; requests may only
  narrow the deployed mask. The manifest binds all original vector bytes.
- Bundle: `K12G | 01 | profile[16] | mask[1] | (slot[1],sha[32])*7`, exactly 253
  bytes; slot 7 is the original input. G is SHA-256 of this exact bundle. It
  does not recursively contain itself, a release ID, an attempt or a fence.
- PG envelope: `K12A | 01 | R[54] | publication[16] | leaves[192] | D7[32] |
  G[32]`, exactly 331 bytes. Publication is a nonzero opaque filesystem batch
  ID, **not** a K2 catalog publication. Evidence is trusted because only the
  authorized supervised host has the command credential; raw bytes are not
  bearer authorization. SQL has no capability to read or prove the FS.
- Eight `run_pin` slots use consumer `agent` and requirement `policy`, `model`,
  `tool-a`, `tool-b`, `wit`, `golden`, `input`, `bundle`; the last is the
  required anchor. Pin frame: `K12B | 01 | slot | profile | mask | digest |
  publication`, zero publication for static objects. Snapshot frame is
  `K12I | 01 | D7`; its digest is distinct from D7 and G.
- Internal committed result: `K12R | 01 | run[16] | point=01 | R[54] |
  publication[16] | G[32]`, exactly 124 bytes. Successful client payload is
  `01 | 00 | run[16] | point[1] | G[32]`, 51 bytes. No raw input or publication
  locator is exposed. Errors are `01 | code`: 01 invalid, 02 unavailable
  (including unauthorized or absent), 03 conflict, 04 permission, 05 artifact
  blocked, 06 active run, 07 in doubt, 08 aborted. CLI exits with that code.

`v30/pg/migrations/0002_k1_start.sql` is additive and requires `0001` first. It
adds one protected static `pgagent_v30.start_profile` per admitted session,
tied to the enrolled principal/workspace and one dedicated host login. No
runtime replacement is exposed; a different enrollment requires a new session
in K1. Dynamic replacement and owner lifecycles are not K1.2.

| Signature in `pgagent_v30` | K1.2 grant |
| --- | --- |
| `register_start_profile_v1(uuid,name,bytea,integer,integer)` | Owner only during trusted installation |
| `start_v1(uuid,text,bytea)` | Dedicated host login via `pgagent_v30_command` |
| `status_v1(uuid,text)` | Same host login, read of the original request |

The runtime routines are SECURITY DEFINER under the NOLOGIN owner with a fixed
search path. K1.1 read-only SQL rights stay unchanged, deliberately excluding
the host-only internal result. The persisted identity is **R only**, never the
331-byte host envelope; replay cannot swap its original publication location.
The bundle and input are re-readable from the pin-bound publication; the PG
snapshot commits the reference frame, not input text. K1.3 must verify the
referred bytes and fail closed if unavailable. The private Unix endpoint checks
its local peer UID and its launcher-configured session; this is not isolation
against a hostile process sharing the host's UID. Status is a read of the original
successful request, **not** a new writer or a tail/dispatcher operation.

For a new command the host verifies the installed static objects and publishes
input and bundle under a fresh private batch before the SQL transaction. It
never scans for or resurrects a previously unreferenced batch. It only opens
an old batch by the authorized original receipt and never replaces broken
historical bytes with the CLI's current input. A database COMMIT response loss
is `in_doubt` at the client, not a receipt or a new key. No successful reply
before COMMIT; missing or corrupt files after a known commit block delivery,
not the already committed database fact. No object removal is implemented.

K1.2 initializes a run and one open point referencing the `started` fact, with
no offer, binding, try, effect or public-stream entry. Its input snapshot is
not K1.3's fully frozen point frame. The host handles one request; it does not
run a model, tool, policy, background worker, or Agent loop. K1.5 can reuse the
same port behind Blood agentd.
