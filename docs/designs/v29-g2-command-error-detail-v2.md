---
id: v29-g2-command-error-detail-v2
revision: 2
status: implemented-for-M7a-validation
date: 2026-12-25
supersedes: M2 command error-detail closed union (reason+key only)
---

# V29 G2 Command Error Detail v2

## 1. Authority and scope

This revision resolves the M7 blocker recorded in
`docs/reviews/v29-g2-closure-m7.md` and required by
`docs/plans/v29-g2-closure-deep-plan-2026-12-25.md` §7a.

The frozen SQL kernel returns `receipt_conflict` with detail
`{reason: "pin_drift", key: <service-key>}` for coeffect tamper/out-of-bounds
branches. The M2 command-port validator previously accepted only `{}` or
`{reason}` and therefore rejected a real, canonical, zero-write SQL error as
`invalid_reply`.

The change is narrow: it extends only the client-side error-detail validator.
It does not change SQL/DDL, error codes, disposition, claim, replay, request
bytes, effect identity, listener behavior, or transaction semantics.

## 2. Error-detail union

The error reply remains exactly:

```json
{"v":1,"error":{"code":"<closed-code>","detail":{}}}
```

`detail` accepts exactly these shapes:

1. `{}`;
2. `{"reason": "<string>"}`; or
3. `{"reason": "<string>", "key": "<non-empty string>"}`.

No other key, type, or empty `key` is valid. `key` is service-key metadata, not
an authorization token or a new control field. The validator does not rewrite
the reply and does not treat the error as success.

## 3. Rejection and transaction behavior

Unknown keys, missing `reason`, non-string `reason`, non-string `key`, empty
`key`, or any other malformed detail remain `invalid_reply`. As before, the
public port and locked command primitive roll back before commit, do not retry,
and publish no success.

The success-reply union, including the M5a `ready_effects` extension, is
unchanged.

## 4. Evidence contract

`v29/tests/test_m2_command_port.py` adds a positive `{reason,key}` vector and
fine-grained negatives for wrong types, empty key, extra keys, and missing
reason. `v29/tests/test_g2_core_matrices.py` changes the three coeffect
TAMPER-OOB lanes to require the public `SqlCommandPort` to transport the
canonical SQL error byte-for-byte with zero durable writes; direct SQL replay
must return the same canonical bytes and remain zero-write.

M2/M3/M5/M6 protective regressions remain mandatory. This revision does not by
itself close M7, G2-Core, or integrated G2.
