# V30 point frame v1

This is the canonical point identity encoding, not the WIT ABI, a runner protocol, JSON/JSONB, or an authorization token. The original bytes are retained. The domain is the ASCII bytes of `pgagent:v30:point.binding:v1` followed by exactly one NUL. `point.binding` is the 32 raw bytes of `SHA256(domain || canonical_frame)`. It is not a field of the CBOR frame. Execution/owner/stream epoch, try number, fence, and Wasmtime ticks do not enter this identity.

## Wire schema

RFC 8949 core deterministic subset: one definite-length 22-pair map (`b6`), keys unsigned `0..21` in ascending order. All keys required. Integers and lengths use shortest forms; only unsigned integers, byte strings, UTF-8 text, the declared arrays, `false`/`true`, and the declared `null` are allowed. No Unicode normalization (no trimming, case folding or NUL stripping). Exact max size is 1,048,576 bytes, excluding the hash prefix. `u32` and `u64` cover their full unsigned ranges (including zero); lifecycle/authorization rules are separate.

| Key | Field | Wire type and scope |
|---:|---|---|
| 0 | version | unsigned `1` |
| 1–5 | lineage, principal, workspace, session, run | respective nonempty text identifiers; not display names or transient process identities |
| 6–7 | point_no, revision | respective `u64` |
| 8 | pin_graph_digest | bstr32, commitment to the complete frozen pin graph |
| 9 | policy_artifact_digest | bstr32, SHA-256 of exact deployed component bytes, not of its source or build lock |
| 10 | state_schema_digest | bstr32, commitment to pinned state schema |
| 11 | state_digest | bstr32, SHA-256 of the exact key 21 bytes, derived by encode and checked by decode |
| 12 | fact_snapshot_digest | bstr32, commitment to full frozen facts, not just the policy projection |
| 13 | candidate_digest | bstr32 or CBOR null (`f6`); null iff no candidate in the input snapshot |
| 14 | offer_snapshot_digest | bstr32, covers resolved offer rows including exact target, arguments, reservation, input, visibility, and approval conditions |
| 15 | input_snapshot_digest | bstr32, commitment to separate frozen input material; never a digest of this frame or its binding |
| 16 | deadline_unix_ms | `u64`, frozen absolute Unix milliseconds; not an engine epoch or relative timer |
| 17 | budget_snapshot_digest | bstr32, commitment to complete durable budget: steps, model cost/tokens, tools, time |
| 18 | remaining | `[steps_left:u32, tokens_left:u64, time_left_ms:u64]`, frozen WIT projection |
| 19 | facts | ordered array of `[kind,reference:u32,summary:tstr,truncated:bool]` |
| 20 | offers | ordered array of `[id:u32, action, min_steps:u32]`, 0–64 entries, IDs unique within this point |
| 21 | state | bstr, 0–65,536 bytes |

Fact tags `0..6` are `started`, `model-batch`, `tools-done`, `answer-candidate`, `user-reply`, `child-done`, `known-failure`, respectively. Fixed action shapes: `[0,mode]` = `ask`, `[1,ref:u32]` = `run-batch`, `[2,ref:u32]` = `publish`, `[3,ref:u32]` = `request-input`, `[4,ref:u32]` = `delegate`, `[5]` = `stop`. Mode `0` is `normal`, `1` `answer-only`, `2` `review-only`. These numbers are frozen, not derived by walking a newer WIT file. An empty fact or offer list is valid at codec level. Facts need not have unique references. Offer ID `0` is legal and not an abstention marker. Arrays retain order; zero `min_steps` is legal.

Only key 11 is locally derived and verified. The other digests, even an all-zero digest, are opaque commitments of the correct width at this seam. Their author/snapshot correspondence is not inferred from the guest-visible lists. Producing, pinning and checking those separately stored preimages is downstream host/kernel work. A verified binding means the bytes match an independently supplied commitment, not that a caller or offer has permission.

## Encode, inspect and verify

`seal` validates typed fields, bounds encoded size before it can exceed the cap, derives key 11, and returns canonical bytes and binding, atomically. `inspect` checks a complete canonical frame plus state digest and returns only an inspected value. `verify` checks the same frame and the externally supplied exact 32-byte binding before allowing projection. Project keys 6,7 and the verified binding to `decision`; key 18 to budget counters, and keys 19–21 to the typed WIT lists and state. Host-only metadata is not added to WIT. Projection uses the frozen clock values, never wall clock arithmetic. Fixture decimal strings and lowercase hex are presentation conventions, not bytes hashed into identity.

## Stable refusal codes

Check `EMPTY_FRAME` or `FRAME_TOO_LARGE` on raw length first, then walk in wire order. At a token check initial byte (`TRUNCATED`), reserved/break (`INVALID_HEADER`) or forbidden indefinite form (`INDEFINITE`), expected type (`WRONG_TYPE`, including floats), argument availability, minimal width (`NON_SHORTEST`), required arity/range/limit, then payload availability and payload content. Whole-map count must be 22 (`ROOT_LENGTH`). At each key check `UNKNOWN_KEY`, then `DUPLICATE_KEY`, then `KEY_ORDER`. In a 22-entry map with all unique known keys, none can be missing. Version: `UNSUPPORTED_VERSION`; text: `INVALID_UTF8`, `EMPTY_IDENTITY`; width: `INTEGER_RANGE`, `DIGEST_LENGTH`; array and discriminant: `ARRAY_LENGTH`, `INVALID_DISCRIMINANT`; offers: `TOO_MANY_OFFERS`, `DUPLICATE_OFFER_ID`; state: `STATE_TOO_LARGE`. A count too large to fit the remaining bytes at the minimum item size is `TRUNCATED`. Check `TRAILING_BYTES` before `STATE_DIGEST_MISMATCH`, then `BINDING_LENGTH`, then `BINDING_MISMATCH`. No partial output is serialized. A build failure, compiler trap or adapter I/O failure is not a successful negative test.

No SQL, production authorization, guest execution, or tool/process protocol is specified by this contract. K0.1 decision fixture bindings are unrelated synthetic values and are not replaced by these point bindings.
