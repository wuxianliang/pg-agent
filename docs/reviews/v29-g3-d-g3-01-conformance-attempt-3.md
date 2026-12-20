# D-G3-01 conformance report, attempt 3 (T5)

**Status: submitted for independent adversarial review. The deviation stays OPEN until
that review accepts this report.** Attempts 1 and 2 were rejected; both were written
before review and both overstated what was proven. This one is written after the bytes
were frozen, and §4 is the part a reviewer should attack first.

## 1. Frozen identity

| item | value |
|---|---|
| head | `12ee4875b25b350e92b5b051d1b7cf9ebed4612a` |
| plan | `docs/designs/v29-g3-d-g3-01-third-closure-deep-plan-2026-12-20.md` (T1–T4) |
| previous rejected report | `docs/reviews/v29-g3-d-g3-01-conformance.md` |

| file | sha256 |
|---|---|
| `v29/exec/ledger.py` | `5db2904dd5de6819aecb454fe118b6c7c4c16ea40234f59768cc40b135f8403e` |
| `v29/exec/native.py` | `804e0e87cb61548ac7c4e249df4016a6707e85fefc54feacf92239a46a5718bf` |
| `v29/exec/native/src/lib.rs` | `eaa75e53864999d5700a552d452135130a115a67b41d86d0e3fa2b2383372f65` |
| `v29/exec/native/src/pg_owner_ledger.rs` | `099c6976981fcd7594278345546ec885ccaa31becb342c2e192dfae6f5ff8952` |
| `v29/tests/test_g3_permit_authority.py` | `6b79bdfd586dba7e2456f3f6fc67b865449c107bb7e2f622340c53925540c378` |
| `v29/tests/test_g3_native_owner.py` | `92b45ab868ca88dac45feff9557d97ed8dba41a9560a5ac0426cb976d3b19a80` |
| `v29/tests/check_g3_d_g3_01_mutations.py` | `853611a7832d862266754f53526ddeb8d1301b77f751fcad98a13f444e163efb` |

A `sha256sum -c` after the second run reported **7/7 unchanged**.

## 2. What changed since the rejected attempt

The rejected report claimed SQL decided fence and expiry. A review falsified that with a
probe: a hand-formed boundary request carrying `expiry + 60000` was accepted and the
forged expiry stored. Ten findings were recorded. The third attempt addressed them:

| finding | disposition |
|---|---|
| F1 caller-controlled expiry | expiry is derived from durable claim facts; the write request no longer carries it |
| F2 wrong owner/fence | the boundary is bound to the locked original incarnation, not merely to *some* active one |
| F3 `Unknown` keeps write authority | ambiguity became a one-way demotion to read-only recovery |
| F4 autocommit breaks atomicity | the transport rejects a non-transactional connection |
| F5 partial evidence matching | typed field-by-field comparison against one durable snapshot; conflicts judged by outcome payload |
| F6 hardcoded IDLE proof | the guard samples real driver state immediately before the action |
| F7 unconservative lease | bounded-RTT clock sample with checked arithmetic |
| F8 unbound boundary reread | receipt verified against the record and recomputed ticket in one snapshot |
| F9 misattributed cases | every credited behaviour now needs a killing mutant; see §3 |
| F10 overstated report | this document, with §4 as its limits section |

One further defect was found and fixed after T1–T3: a **cross-thread flake** in B4. The
claim insert's conflict target covered `(execution_id, attempt)` but not the canonical
ticket unique constraint, so the losing thread sometimes surfaced a raised `23505` as
`Conflict` and sometimes an `Invalid` from the pre-check — the outcome depended on
interleaving. The conflict target is now bare and the loser's reason is disambiguated
deterministically by re-reading. Measured: 1 failure in 6 runs before, 18 consecutive
passes after (8 on the pre-T4 baseline, 10 on the T4 bytes).

## 3. Evidence

| gate | result |
|---|---|
| `test_g3_permit_authority.py` | 109 cases |
| `test_g3_native_owner.py` | 26 cases |
| `check_g3_d_g3_01_mutations.py` | 85 audit cases, **35/35 mutants killed**, 11 unwitnessed |
| full suite | 22 gates, **735** cases |

Two independent `--full` invocations on the frozen bytes, both:

```
g3_aggregate=pass commands=15   (all fifteen named commands pass)
g3_regression=pass through=G3-S8 gates=22 cases=735
```

The frozen evidence held in both: G1 `migration_accept=pass_green`, `vectors_pass=5`,
`execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`;
G2 `accept=pass` and `evidence=pass`.

The mutation audit is fail-closed: a surviving mutant, a masked mutant, a missing
witness, a broken registry entry or a non-passing pristine baseline fails the audit. Each
killed row records the target line, a byte digest and the exact assertion text that
killed it.

## 4. Explicit limits — what this report does NOT prove

The audit credits 35 behaviours and lists **11 as unwitnessed**. They are not silently
dropped; they are enumerated here with the reason the audit records:

| behaviour | why there is no witness |
|---|---|
| `B10-exact-reread-projection` | no narrow production mutant isolates projection loss without masking an earlier lane |
| `B11-post-claim-ack-no-remint` | duplicate protection is witnessed in B2/B4, but the exact post-ACK retry lane has no distinct narrow mutant |
| `B13-inflight-conflict-mapping` | the `55P03` fixture is retained as a witness, but no transport mutant isolates only the mapping branch |
| `B16-missing-reread-typing` | missing-shape assertions are retained; no honest narrow mutant was identified |
| `B5-rust-missing-permit-custody` | fabricating first-write custody would require inventing a permit API — structural |
| `known-not-sent-positive-settlement` | the missing-proof negative is retained; the positive lane has no independent production mutant |
| `owner-boundary-ack-no-action` | continuing after `Unknown` cannot be narrowly mutated without redesigning the Rust control flow |
| `owner-obligation-cas` | bypassing both SQL CAS checks is a multi-site rewrite, not a mutant |
| `owner-repeat-intent-no-action` | the repeat lane is asserted; its stage/no-action split has no narrow targeted mutant |
| `owner-unprivileged-role` | role enforcement is asserted; weakening database grants is outside the production mutation model |
| `settle-ack-exact-replay` | positive settle replay is retained; the ACK-loss-specific lane has no distinct mutant |

Beyond the audit, four things remain unproven and must not be read into this report:

1. **No per-stage double runs.** Both `--full` runs are against the final cumulative
   bytes. There is no frozen D1-only, D2-only or T4-only artifact.
2. **No cross-process concurrency.** The competition evidence is cross-thread within one
   process; two independent OS processes racing the same claim is not exercised.
3. **Lease provenance is a private entry contract.** `lease_until_ms` is supplied through
   the private owner entry; there is no separately transported lease object or admission
   opcode proving its independence, and the clock/RTT arithmetic is conservative but
   simpler than a full proof.
4. **Production caller breadth.** The native owner FFI entry drives SQL through the
   production callback transport, but no broader external production caller was rewired.

## 5. What the reviewer should attack

1. §2's F1–F8 dispositions: is each actually enforced, or merely present?
2. The 35 credited behaviours: name any that would still pass with its behaviour removed.
3. The 11 unwitnessed rows: is any of them *witnessable* — that is, is the recorded
   reason an excuse rather than a structural limit?
4. The flake fix: does the deterministic disambiguation actually cover every interleaving,
   or did it narrow the window?
5. §4: is anything there understated?

A green suite is not the argument. Both previous attempts were green.
