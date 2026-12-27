# V29 G5H-R2-08 Oracle review (2026-12-28)

Candidate: `50045013` (conformance + residual ledger). Review mode: independent RepoPrompt Oracle chat, static review, no SHA checkout or live rerun.

Verdict: **REQUEST CHANGES — R2-A not accepted; R2 PASS withheld.**

## P0 findings

1. `worker.drive` gateway exception/invalid result can still produce an eligible `send_uncertain` and reach caller settlement.
2. `_committed_replay` checks only digest length; it does not verify terminal payload, receipt binding, or canonical output digest.
3. `_authoritative_context` allows a missing owner and fills identity from the database; caller identity is not fully cross-checked.
4. T2 discard is transaction-instance local; a later composition can reuse the connection (F05 test explicitly reuses `rt`).
5. Authority path not proved: smoke seeds `requests/session_bindings` and UPDATEs effects to simulate re-claim.

F14/F16 `PASS-by-invariant` are not sufficient to claim 17/18 PASS.

## F17

BLOCKED-by-schema is **not accepted**. F17 is V25 projection-only recovery priority, not a Harness stream/effect inconsistency. Recommended fixture: committed claimed effect -> V25 settlement facts -> interrupt before Cordis projection -> GC-08 projection worker -> assert zero Harness send/T1/T2/G5 execute and zero second settlement. Status should be OPEN — fixture not demonstrated.

## F06/F07

Crash injection accepted; recovery closure missing: exact prepared-only stream (not `events >= 1`), new-connection retry with the old token, zero duplicate execution and zero second settlement.

## Required minimum fixes

- FIX-A opt-in exceptions/invalid results/rejections fail closed; zero caller settlement.
- FIX-B replay must use the verified R1 committed outcome reader; unverifiable -> stop_recovery.
- FIX-C full claim token/run/binding/input cross-check; no DB fill-in; F14/F16 negatives.
- FIX-D discard propagation across shared writer lifetime; ACK-loss recovery on a new connection.
- FIX-E formal session/run authority and real re-claim; remove direct DML from acceptance.
- FIX-F F06/F07 recovery evidence; F17 fixture with correct semantics.
- FIX-G corrected ledger and F18 p50/p95/throughput; rerun and re-review final SHA.

This review does not approve R2-08 completion or production activation.
