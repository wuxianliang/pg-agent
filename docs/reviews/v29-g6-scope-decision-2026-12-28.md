# V29 G6 scope decision (D-G6-01) — B scope accepted

**Date:** 2026-12-28
**Decision source:** direct user instruction: “接受 B 口径（C17+Rust+MoonBit），把 D-G6-01 按 B 记录为已选择/已接受”.
**Status:** scope decision recorded; **D-G6-01 = RESOLVED（R-10）**.

## Decision

The user explicitly selects **B scope** for G6-S1:

- S1 acceptance scope = **C17 + Rust + MoonBit** (MoonBit conditional as recorded in the G6-1 contract);
- original **A scope** = C17 + Rust + JS/TS is **not satisfied** and is not renamed, waived, or claimed as met;
- JS/TS S1 verdict remains **NO-GO** and S3/deferred remains **INCONCLUSIVE / 未评估**;
- no JS formal tree, no C/C++/C++20/WAT/host-side substitution, and no Wasmtime 52 JS evidence.

The recorded G6-S1 result remains **PASS under B scope**; the G6-1/2/3 R2 requalifications and G6-4 17/17 result are unchanged. This decision resolves the administrative scope deviation **D-G6-01**; it is a user scope choice, not new machine evidence, and does not require re-running the G6 gates. The ledger is now **9 RESOLVED / 0 OPEN**.

The decision does **not** change production activation, frozen SQL/control/manifest bytes, migration set/profile, G5 ceilings, or the G6-4 evidence boundary. `review-r2` ([final review](v29-g6-final-review-r2.md), sha256 `938a298bf1f7b60c47ae4e43a4b8490e32bcbee10bae4d53cf8fa7d333358723`) and earlier G6-1/deep-plan excerpts were written before this user choice and retain their time-of-review `D-G6-01 OPEN` statements as historical evidence; current status is this record, the ledger R-10 entry, and the current-status blocks in the matrix and README.

## Commit / evidence

- G6 implementation and revision-2 evidence were committed and pushed as `04e1d6b905deaa4a2a687ea063e158883a3388b9` (`v29: close G6 with formal disposition probes and G6-S1`).
- The G6 final closeout status and uncommitted/unpushed wording are corrected in the follow-up documentation commit that includes this record.
- Previous authorization-owned records and the revision-1 review remain historical and are not rewritten.

## Linked records

- [G6 deviation ledger](v29-g6-deviation-ledger.md) — D-G6-01 / R-10
- [G6 conformance matrix](v29-g6-conformance-matrix.md) — current scope and G6-4 closeout
- [G6 final review](v29-g6-final-review-r2.md) — historical pre-decision ACCEPT
- [G6 guest contract](../designs/v29-g6-guest-contract-2026-12-28.md) — original B-scope contract record
- [G6 deep plan](../plans/v29-g6-deep-plan-2026-12-28.md) — original planning record
