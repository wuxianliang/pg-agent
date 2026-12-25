---
id: v29-g2-command-reply-v2
revision: 2
status: implemented-for-M5a-validation
date: 2026-12-25
supersedes: M2 command success-reply closed union (ready_effects only)
---

# V29 G2 Command Reply v2

## 1. Authority and scope

This revision resolves the contract conflict recorded in
`docs/reviews/v29-g2-closure-m5.md` and required by
`docs/plans/v29-g2-closure-deep-plan-2026-12-25.md` §3a. The frozen SQL kernel
and `docs/designs/v29-g2-advance-port.md` already define `ready_effects` on
success replies; the first M2 command-port validator incorrectly treated every
occurrence of that key as outside the closed success-reply union.

The revision is deliberately narrow. It changes only the client-side validator
for the existing `v29_cordis.advance(uuid,bytea)` command response boundary. It
does not change SQL/DDL, request bytes, effect identity, disposition semantics,
replay bytes, claim semantics, error codes, listener scheduling, or any driver
reducer. No arbitrary extension keys are admitted.

## 2. Success-reply union

A success reply still requires exactly the existing base fields:

```json
{
  "v": 1,
  "disposition": "committed|replay|deferred",
  "effect_id": "canonical-uuid",
  "emitted": ["canonical-uuid"],
  "revision": 0,
  "claim": null
}
```

`reason` remains optional text. In addition, `ready_effects` is now optional.
No other top-level key is valid. Absence of `ready_effects` is unchanged and is
the ordinary command shape. An empty array is valid because the schema itself
emits that shape on some listener/event reply paths.

When present, `ready_effects` must be an array. Every element must be exactly:

```json
{"effect_id": "canonical-uuid", "kind": "listener_call"}
```

The exact closure is enforced as follows:

1. the value is a JSON array;
2. every element is an object with exactly the keys `effect_id` and `kind`;
3. `effect_id` is lowercase hyphenated canonical UUID text under the existing
   port canonical-UUID rule;
4. `kind` is exactly the string `listener_call`;
5. no `effect_id` occurs twice; and
6. every `effect_id` is a member of the reply's `emitted` set.

Array order is not part of equality and is not otherwise constrained. The
validator does not invent `ready_effects` when SQL omits it, does not rewrite
the reply, and does not treat `ready_effects` as proof that a listener may be
executed. It only validates the schema-produced reply metadata before commit.

## 3. Rejection and transaction behavior

Any unknown top-level key, wrong `ready_effects` type, malformed element,
wrong kind, non-canonical UUID, duplicate ID, or ID outside `emitted` is
`invalid_reply`. As with all precommit reply-validation failures, the public
port and locked command primitive roll back before commit, perform no retry,
and publish no success.

The error reply union is unchanged and remains exactly:

```json
{"v": 1, "error": {"code": "...", "detail": {}}}
```

with the existing error-code and detail closure. `ready_effects` is not valid
on an error reply.

## 4. Evidence contract

`v29/tests/test_m2_command_port.py` replaces the incorrect negative vector
"ready_effects is outside the closed receipt union" with positive vectors for
an absent, empty, and schema-shaped non-empty value, plus fine-grained negative
vectors for each rejection rule above. Live evidence uses the real G2 migration
chain and a host listener activation continuation driven through
`SqlCommandPort`; the returned non-empty `ready_effects` must exactly reference
ready host `listener_call` rows present in `emitted`. Ordinary non-listener
command replies must remain in the original base union.

M3 dispose driver and dispose recovery are protective regressions for the
shared locked command primitive and stored-response validation. This revision
does not close or advance M5; it only removes the reply-contract blocker so M5
can be evaluated separately.
