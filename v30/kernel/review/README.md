# K1.7 private candidate representation — candidate slice, not a complete runtime

A candidate's UTF-8 bytes are at most 65,536 bytes, nonempty, with no NUL,
unsupported control bytes, overlong UTF-8, surrogate encodings, or scalars
above U+10FFFF. Text bytes are preserved verbatim; the filesystem helper does
not normalize or regenerate them. For public views an authorization check must
still occur before any file read or text delivery.

`K17C | 01 | canonical-CBOR-array(5)` commits the exact ordered tuple:

1. run ID (16 raw UUID bytes in a CBOR byte string, nonzero),
2. stream epoch (positive unsigned integer representable by PostgreSQL `bigint`),
3. source effect ID (16 raw UUID bytes in a CBOR byte string, nonzero),
4. byte length (positive unsigned integer, ≤65536),
5. raw SHA-256 of the exact content (32 raw bytes in a CBOR byte string).

There are no trailing bytes, alternate CBOR forms, supplied filesystem paths,
or supplied candidate text in the descriptor. The eventual decision snapshot
uses the artifact digest in key 13 and the private fact digest in key 12; they
are distinct commitments. The born `answer-candidate` local reference is still
point-local and does not act as a file credential. The input state `[1]` is not
a positive review result.

## Filesystem and authority

The trusted local host passes an owned `0700` private root descriptor. Within
it, the store uses `candidates-v1/<run hex>/<epoch decimal>/<source effect hex>/<digest hex>`.
Canonical components are generated from typed bytes; no caller-selected path,
symlink, hard-linked object, writable finalized object, or broad directory
permissions are accepted. An exact validated retry does not replace an object.
A different candidate for the same scope has a different descriptor; the
registered current pointer and immutable source receipt, not directory lookup,
determine which declaration the product authorizes. Source evidence may be
bound only after the bytes, name and parent directory entries are durable.
Unreferenced/failed private objects are not public and the helper does not
reclaim them. The store owns no PG connector or transaction and never logs
candidate bytes.

`0007` defines private descriptor tables and adds the model-batch and later
Normal claim/accept slices plus candidate dispatch and registration via
settlement, and dispatches the bound ReviewOnly attempt. The sender source
and Publish path are qualified only by the final two-round gate described
below. The current pointer and `candidate_review` row still do not constitute
approval: the writer verifies the original authorized owner, fenced attempt,
exact review request, verdict and logically settled receipt against the same
current candidate before Publish. `candidate_store_check.c` remains a scoped
component check for a newly created private directory, not the stage gate.

## First production continuation slice

The runtime `claim_decision_v1` delegates point 1 to the private, unchanged
Started implementation. The new point 2 branch can freeze only the actual
K1.6 `model-batch` continuation of that Started effect. It re-derives the whole
K16G tuple from the original acceptance, known authorization evidence, exact
receipt, and settled fact. The model result fixes slots 3/4; for the two
synthetic read-only tables the arguments are the validated operand byte modulo
4 for A and the next index modulo 4 for B. This mapping does not consult
strategy state for tool access and never adds an unpinned slot. Both slots must
already be admitted by the actual Start mask and the owner-only `accept_profile`
(versioned bundle and two tool credits); this slice does not widen or create
an enrollment. No tool is invoked by Claim.

The new branch commits the same 22-key canonical point/K13R and bounded
K13E tries consumed by the previous runner. Its two ordered members are K14O,
so the existing batch acceptance, authorization, and settlement contracts
remain the consumer. The claim key stays principal/session-scoped. An original
key can reread only the same frozen bytes; a new key can charge at most the
remaining try. `test_review_batch.py` drives this bounded slice through actual
owners once the capacity preflight permits it; it also covers the second-model
point through acceptance, but is not the K1.7 publication gate.

## Private second-model context

`k17_tools_context` derives the context for point 3 only. It pairs the two
members by the original accepted ordinal, not receipt arrival order. Every
member must have the original accepted offer/body, pinned slot, fenced send
boundary, an exact known `K16E`, and the corresponding settled `K16R` and
private fact. The helper requires the contiguous predecessor/accept/settles/
continuation fact chain, re-derives the two bounded arguments from the original
model seed, reconstructs all `K16G` bytes and verifies exactly one last-member
receipt points to point 3. A known business error is still present
at its accepted ordinal; unknown evidence cannot be projected as known. A
predecessor frame or sibling receipt that does not match is not repaired.

```
K17T | 01 | run[16] | predecessor:u64=2 | tools_done_fact_seq:u64 | count:u32=2
     | (ordinal:u32 | slot:u8 | outcome_class:u8 | operand:u32 | value:u32
        | SHA256(K14Q)[32] | SHA256(K16R)[32])*2
K17O | 01 | local_offer_id:u32 | family:u8=0 | mode:u8=0 | point:u64=3
     | fact_ref:u32 | model_pin[32] | SHA256(K17T)[32] | deadline_ms:u64
```

The versions have exact lengths 197 and 95. Integers are big endian; the
fact reference must fit `u32`. `tools_context.c` checks the exact run, local
ID, nonexpired deadline, committed context digest, actual model pin and the
bounded synthetic outcomes before returning their typed values. No draft or
verdict is encoded here; this helper itself provides neither an authoritative
DB read nor permission to execute the owner. The standalone C checks and the
PG batch slice cover different seams; neither is the final two-round
review/publication gate.

## Second Normal claim and acceptance

Only the `tools-done` point 3 uses the new branch of the existing Claim and
Accept ABIs. Earlier operations delegate to restricted legacy implementations.
Claim treats `K17T` as already proved private input and offers one Normal Ask
in the existing 22-key frame. The original segment's input pin remains in key
15; the new typed context is independently committed by the fact and offer
hashes. On the first claim, `answer_freeze` fixes the clock projection, and
the usual K13E limit charges at most two tries. Accept rebuilds canonical
bytes from the same clock projection and authoritative pins, receipts and
budget, matches the exact offered operation and allowable try, and invokes
`pgagent_native.check_offer`. Historical acceptance is a readback under
current authorization; a changed proposal conflicts. A repeat does not create
another effect, reserve, or transition.

The accepted effect body is `K17Q | 01 | K17O[95] | K17T[197]` within K14Q
family Normal; the body has 297 bytes. The new member reserves 1 step and
1024 tokens. Existing closing and mandatory review holds stay reserved for
their original purpose. The original generation still rejects K17Q before
creating an attempt. The candidate generation passes the original static
artifact and publication checks, verifies the typed context, and uses the
same Claim/Authorize/Live Witness and one-use Blood permit. A known model
result only creates a private candidate; it cannot itself publish.

## Candidate result handoff (private integration primitives)

`k17_answer_material` reconstructs the exact K15 request tail for the original
p3 effect from the consumed decision, acceptance and acceptance fact, charged
tries, tool receipts and pins. It does not use the open-point offer helper.
`k17_answer_send_payload` additionally requires a current executing run, a
claimable/in-flight effect, exact available member holds and conservation.
They grant nothing to runtime roles. The existing private `k15_payload`
selects the K17Q branch only for the candidate sender generation; all other
points use the original payload builder. The connection's generation setting
is a format discriminator, not a substitute for owner admission.

`answer_evidence.c` is an internal adapter for the existing sender, not an
independent sender. It checks the full matched `K15C`/`K15A`/`LIVE_WITNESS`
bytes, request/offer hashes, committed IDs, actual scope and invocation-time
lease before parsing the two typed results. The trusted caller still owns
SQL commit acknowledgement, authenticated witness transport, artifact reads,
all-connections IDLE and the one-shot permit. After the real owner returns,
its actual bytes are privately persisted and read back through the scoped
store. Only then can this adapter return:

```
K17E | 01 | K16I tuple without its magic[112] | known candidate=01
     | K17C length:u32 | canonical K17C
```

For this normal candidate branch the object epoch is 1, *not* the owner
epoch from the fenced attempt. Total length is 198–202 bytes. No draft bytes
or caller-selected paths are in this evidence. Private `k17_candidate_evidence`
independently checks the exact original committed authorization under the live
execution binding and the canonical same-run/source descriptor. First writes
also re-derive K17Q from the consumed decision and original pins; replay checks
the immutable stored observation, not current profile/pin eligibility.
The store's generic positive-epoch codec is not the K17E adapter: that
adapter and validator accept exactly object epoch 1. An object without the
registered private row is residue, not a candidate. There is no directory
scan, automatic adoption as authority, or reclaim path. Reuse of identical
bytes at the same path is only a filesystem integrity check; K1 permits no
replacement attempt for the same effect. The component fixture is not proof
of a live owner or committed SQL boundary.

## Candidate outcome and settlement

The original `record_outcome_v1` and `settle_v1` entry points keep their
signatures, grants, request keys, lock order, and single outcome/receipt tables.
The added p3 branch requires the original authenticated attempt and exact
K17Q. A known outcome carries K17E; unknown still uses the original K16E
unknown tuple, blocks the run, and cannot be replaced by a known observation.
No runtime role can directly register a descriptor. No content is passed to
PostgreSQL by this handoff.

Only a timely, advancing known settlement installs the immutable candidate,
its current pointer and the single point-4 `answer-candidate`, in the same
transaction as the original member charge, receipt and settled fact. The
private successor fact (`K17F | 01 | SHA256(K16R) | u32 len | K17C`) binds
the same descriptor and receipt; it is not a verdict. Late known settlement
accounts for the sent member without creating a current candidate or opening
a successor. Writable replay and the original read-only lost-ACK path check
candidate-specific receipt coherence, including the exact settled fact for a
late result; neither charges again. The installation rejects preexisting
later effects and a missing or ambiguous 0006 evidence check instead of
reinterpretating earlier history. It still admits an unconsumed point 3.

The internal `answer_store_port.c` contains the sender-side calls to the
existing Record and Settle ports. It checks transaction mode and exact binary
replies (original tuple and SHA; next point 0 or 4). It never opens connections,
starts or commits a transaction, dispatches an owner, or retries. The sender
must supply evidence encoded from its confirmed invocation, keep the original
keys and verify COMMIT/IDLE. Unknown can be recorded but not settled. An
ambiguous settlement can only be read in an independent READ ONLY transaction
with the original key. The port binds the expected run/effect to the result
packet and distinguishes a definitive conflict from unverified reply bytes.
A conflict does not permit re-keying or another send.

`candidate_generation.py` overlays the pinned original Blood loop and C port
when building the candidate-capable `agentd`. The compiled synthetic owner
formats private candidate bytes using both actual ordinal-bound tool outcomes
(return class, operand and value). The C host only buffers and stores its
returned bytes; no status, receipt, report, or ordinary log contains the draft.
The scoped gate builds the original regression and this generation offline,
then drives known, same-key lost-ACK readback, and unknown cases in fresh
private PostgreSQL instances. It is not a substitute for the final mandatory
review/publication gate; that separate gate has since run and is recorded
below.

## Candidate-bound ReviewOnly acceptance

The evaluation path starts from the exact known p3 observation, fenced
attempt, original receipt and candidate point. It verifies that those rows
refer to the same current descriptor. It does not re-authenticate the
historical run under the execution login from an evaluation connection.
The evaluation caller's session authorization remains separate.

Point 4's canonical frame reserves key 13 for the actual candidate content
SHA and key 19 for the local candidate reference. With mandatory review,
the offer list contains only Ask(ReviewOnly), family 0 / mode 2. Even a
forged Publish selection or state `[1]` cannot bypass Accept's independent
check. With optional review, Publish is offered; ReviewOnly appears only if
ordinary review funds exist. An offered Publish still requires exact
artifact readback and the closing checks below. The two charged Claim
tries share one immutable freeze.

`K17V` is the 128-byte offer: `K17V|01|u32 offer|u8 family|u8 mode|u64
point|u32 ref|model SHA|descriptor SHA|source receipt SHA|u64 deadline_ms|u8
mandatory`. A review effect uses the original K14Q family 0, singleton
member, with body `K17W|01|K17V|u32 descriptor size|K17C`. It has no tool
payload. Accept calls the original native verifier and writes one review
effect plus one candidate link, never a verdict. Exactly two mandatory hold
rows move to the member in the same transaction without charging the run
budget again. In this case the policy sees exactly the dedicated 1 step /
1024 tokens, not that allowance added to the ordinary free balance. Optional
review instead consumes ordinary available funds. A Publish-only optional
point exposes only the held closing step, with no model tokens.

## Candidate-bound review dispatch and settlement

The historical helper independently rebuilds K17W and the original K15
payload tail. For the candidate-capable sender, Claim/Authorize and the
independent read-only witness use the live check: exact executing point,
original deadline, pending held member, and no previous outcome. The same
one-use permit gates the verified private object read; Blood reviews only its
bounded bytes and takes no tool or SQL capability. Missing or damaged content
cannot become a known verdict. The original sender still refuses K17W.

`K17J | 01 | original K16I tuple without magic[112] | verdict:u8 | SHA256(K17C)[32]`
is the 150-byte known evidence. `02` is affirmative, `04` is denial; unknown
is the existing 118-byte K16E class `03`. The tuple binds the original model,
candidate and mode through the request digest. On first record or settlement,
the writer revalidates the accepted request and the current candidate, not a
state byte from the strategy. Review evidence validators do not replace the
sender's real commit, live witness or permit.

The compiled synthetic reviewer first validates the complete private
candidate: fixed shape, ordered tool rows, paired operands and exact tool
values. A structurally valid operand-2/operand-3 candidate is its closed
denial class and returns `04`; every other valid class returns `02`. The
scoped denial fixture therefore reaches denial through the real model,
private store and one-use permit. It does not inject a verdict, receipt or
policy state into PostgreSQL.

A timely affirmative receipt opens exactly point 5 with the same candidate,
using `K17A | 01 | SHA256(K16R) | SHA256(K17J) | u32 size | K17C` as its
private `answer-candidate` fact. An affirmative result that is too late still
accounts for the sent member but does not produce an approval successor.
Denial in the executing stage charges the delivered review, releases the
unused closing step, records explicit `review-denied`, and commits failed
status with an empty sealed stream. Unknown remains blocked, with no
settlement or successor. Readback checks the original proof and these effects
without repeating charges. `k17_qualifying_review` requires an actual
same-candidate affirmative successor and grants no Publish authority itself.
The C ReviewOnly parser/reply checks have no owner or PG execution capability.
The live approval predicate additionally requires the open p5 head, a current
run Deadline and no stream head; historical receipts are not approval to
publish again.

## Sealed publication and authorized readback

Point 5 offers only Publish with the same local reference and candidate
content digest as point 4. It re-derives the canonical frame from the current
candidate, exact affirmative review receipt and verdict; the K17V Publish
offer commits that receipt, not a marker in policy state. Direct Publish at
point 4 instead commits the original candidate receipt and independently
requires review to be optional.

After Claim, the trusted local owner (`check-publish-4` or `check-publish-5`
in the candidate-capable generation) obtains an exact private target. K17B
binds run, point, charged try, current owner/epoch, binding, exact Publish
offer hash and descriptor. The host completes the lookup, verifies the full
private object from its configured root while PG is idle, wipes its buffer,
then records a short-lived observation under the same run and point locks.
This port only trusts the authenticated execution owner's readiness report.
It cannot select a proposal, assert review, mint a permit or publish. The
evaluator cannot write an observation or choose a filesystem locator. There
is no cross-resource atomic commit: K1's private immutable objects are kept
pinned to the trusted root; if an object later disappears or is corrupted,
the reader fails closed instead of serving substitute bytes.

The original Accept writer rechecks the current try, candidate, closure,
clock, owner-bound artifact observation and closing hold. In one transaction
it consumes that step and point, updates the succeeded run and fact head,
creates a sealed epoch-1 head, appends the approved descriptor and seal,
and stores the exact proposal and acceptance reply. No new external effect,
attempt, authorization, outcome, or settlement receipt is created. A same
proposal can be read back under the original or an alias key; a changed
proposal conflicts. No path can append to a preexisting stream head.

- Seq 1: `K17P | 01 | u32 size | K17C`.
- Seq 2: `K17Z | 01 | run[16] | epoch:u64=1 | hi:u64=2 | SHA256(seq1)[32]`.
- Accept reply: `K17U | 01 | binding[32] | epoch:u64=1 | hi:u64=2 | SHA256(seq1)[32]`.

`read-published` uses the existing readonly session binding and stream view,
which exposes these frame types only for a succeeded, sealed run. It verifies
the two parts and their run, then checks the actual file length/digest outside
SQL, and queries the authorized projection again before emitting the approved
bytes. It never resolves arbitrary digests or logs the candidate.

The scoped gate authors mandatory Review→Publish, direct p4 Publish, optional
Review→Publish, actual synthetic denial and unknown cases. It also checks a
same-key concurrent p4 claim, wrong review effect/attempt/model, an unsettled
predecessor before p5, and the absence of draft bytes in every persisted
bytea surface used by the run. `test_review_private.py` builds the same
candidate generation once and runs all seven scoped cases in two fresh
private-PostgreSQL rounds. Its 25-entry matrix requires every named route and
negative case in both rounds, compares check sets and source pins, and keeps
snapshot/export, independent verification, provider/network and K1.8/K2
explicitly outside the result. The primary two-round gate has now run after a
6 GiB peak plus 10 GiB reserve preflight: one pinned build and fourteen fresh
private-PostgreSQL traces passed all seven cases in both rounds and all 25
per-case matrix entries. The run exposed and fixed one test snapshot-order bug
and one PL/pgSQL parameter/column ambiguity in `k17_candidate_receipt`; the
passing source pins are recorded by the retained gate. Independent native
read-only verification reconstructed both rounds from the fourteen retained
case artifacts, checked all 25 matrix entries, source/artifact pins, compiled
Blood/PG evidence and the full draft-byte scan; it returned PASS. Snapshot/
export, provider, network, owner lifecycle, K1.8 and K2 remain outside this
result.
