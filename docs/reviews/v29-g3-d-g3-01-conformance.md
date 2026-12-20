# D-G3-01 conformance report (D4)

**Status: REJECTED by independent adversarial review. D-G3-01 remains OPEN.**

This is the second closure attempt for this deviation, and the second to be rejected. The
sections below are kept as submitted so the record shows what was claimed; §6 records what
the review found and which claims are retracted.

---

## Original submission (retained for the record)


## 1. Identity of the reviewed bytes

| item | value |
|---|---|
| head | `382a7683419941b64a3eb6474758a62af68836c1` |
| plan | `docs/designs/v29-g3-d-g3-01-deep-plan-2026-12-20.md` (D1–D3) |
| investigation | `docs/reviews/v29-g3-d-g3-01-investigation-2026-12-20.md` |

| file | sha256 |
|---|---|
| `v29/exec/ledger.py` | `dd4a1714ea8d23981f08abcf90b7d5836f316fa1fda4a587e2d583448eb89f16` |
| `v29/exec/native.py` | `ac483501d166a93768fca2790d55b114bd90ff087aa64468287066fea2cdd673` |
| `v29/exec/native/src/lib.rs` | `a2eedc3835b978ecb5dfb9dd1840ca1cfa45ce493f8c1a264c120417ed2ef582` |
| `v29/exec/native/src/pg_owner_ledger.rs` | `ce2a24c318993744064b000d71a55b152b1f22a07c7625556772e64a658e1f45` |
| `v29/exec/native/core_custody.rs` | `cefeb84d999d72948e7c8d9240c37907135510352ead607ad89704bad6cfe0a3` |
| `v29/tests/test_g3_permit_authority.py` | `b895f36336b0bfc158eeb342bc4d091d259a4f7661f0e4a7aa8e75f2f7f82eb9` |

Both full runs below were executed against these exact bytes; a `sha256sum -c` after the
second run reported 6/6 unchanged.

## 2. What the implementation now does

**PostgreSQL is the authority** for claim, boundary, fence, expiry and time — the Rust
callback layer marshals parameters and results and does not decide authorization.

- **Claim**: locks the active owner incarnation, derives the authorization expiry from
  `max_action_deadline_ms` plus the database clock, and only an acknowledged winning
  insert authorizes exactly one `issue_permit`. A committed-but-unacknowledged claim is
  reported `Unknown`; the caller recovers by rereading.
- **Boundary**: the transaction revalidates the record's ticket digest against the
  presented permit, requires `core_state = 'CLAIMED'`, transitions `CLAIMED →
  DISPATCHED`, generates the boundary id in SQL, and stamps `committed_at_ms` from
  `clock_timestamp()` after lock acquisition. A matching committed ticket replays the
  original boundary with its original timestamp and never creates a second.
- **Custody**: the process-wide "already issued" set was removed — SQL uniqueness is the
  deduplication authority — while the thread-local *nesting* guard stayed, because it
  guards a different thing.
- **Recovery**: `revalidate`, `settle`, `reconcile_original`, `reread_record` and
  `reread_boundary` are implemented over the callback protocol (opcodes 22–26 are no
  longer refusal stubs), with typed request/response forms.
- **Generated tree**: `v29/exec/native/v25-core/**` is produced only by
  `tools/compose_v25_exec.py`; `--check` passes on the reviewed bytes.

## 3. Evidence

### 3.1 Gate results

| gate | cases |
|---|---|
| `v29/tests/test_g3_permit_authority.py` | 71 |
| `v29/tests/test_g3_port_manifest.py` | 76 |
| `v29/tests/test_g3_v25_core.py` | 20 |
| `v29/tests/test_g3_native_owner.py` | 23 |
| full suite (`--through G3-S8 --full`) | 22 gates, **694** cases |

### 3.2 Two independent full runs

Run 1:

```
g3_aggregate=pass commands=15 ... (all fifteen named commands pass)
g3_regression=pass through=G3-S8 gates=22 cases=694
```

Run 2, a separate invocation on the same bytes:

```
g3_aggregate=pass commands=15 ... (all fifteen named commands pass)
g3_regression=pass through=G3-S8 gates=22 cases=694
```

The frozen evidence held in both runs: G1 `migration_accept=pass_green`,
`vectors_pass=5`, `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`;
G2 `g2_accept=pass` and `g2_evidence=pass`.

### 3.3 Behaviour covered

The replacement gate counts behavioural cases, not source greps. The scenarios it
exercises include: claim with no active incarnation; claim for an existing attempt;
duplicate claim of the same record; boundary before claim; boundary with a stale fence;
boundary after authorization expiry; boundary whose ticket digest does not match;
committed boundary re-presented in a fresh transaction; the observable `DISPATCHED`
state; claim ACK loss with a reread; boundary ACK loss with a reread; concurrent
boundary insertion; revalidate against a stale owner; settle outcome mismatch; and
`reread_record` for a missing record returning `Ok(None)` rather than `CorruptState`.

## 4. What this report does NOT claim

Recorded deliberately, because the previous closure overclaimed.

1. **No per-stage double runs.** The two valid `--full` runs are both against the final
   cumulative D1+D2+D3 bytes. An earlier D1-boundary run was invalidated when D2/D3 edits
   landed mid-run, so there is no separately frozen D1-only or D2-only artifact.
2. **Mutation coverage is partial.** Five high-risk mutations were applied and detected;
   the full B1–B16 matrix was not exhaustively mutated.
3. **Weaker-than-planned witnesses** remain in six places: the exact equality-timestamp
   expiry lane; concurrent same-attempt claim competition across genuinely independent
   processes; exhaustive Unicode/JSON identity round trips; a policy-approved
   attempt-number-greater-than-one sharing an idempotency key; field-by-field durable
   evidence equality in reconcile; and lease validation, which is conservative but
   simpler than a complete clock/RTT arithmetic proof.
4. **Production caller breadth.** The native owner FFI entry is real and drives SQL
   through the production callback transport, but no broader external production caller
   was rewired.
5. **G4 and later gates** are untouched by this report.

## 5. What the reviewer should do

Attack §2 and §3, not §1. Specifically: find a scenario where a second permit can be
minted, a second boundary can be committed, a replay returns a different boundary or
timestamp, a stale fence or an expired authorization is accepted, the state does not reach
`DISPATCHED`, or one of the 71 cases would still pass with its behaviour removed. If any
of that is possible, this report is wrong and the deviation stays open.

---

## 6. Review outcome: REJECTED

The independent adversarial review returned **reject**. What it falsified, with probes
rather than reading:

| # | finding | consequence |
|---|---|---|
| R1 | **PostgreSQL does not decide boundary expiry** — the transport trusts a caller-supplied expiry and stores it. A hand-formed production-wire boundary request carrying `expiry + 60000` against an already-expired claim returned `Committed` and persisted the forged expiry | §2's claim that "SQL is the authority for expiry" is **retracted** |
| R2 | **wrong owner/fence scalars are accepted** — a boundary carrying owner facts that do not match the active incarnation is not refused | §2's fencing claim is **retracted** |
| R3 | **recovery after `Unknown` is too permissive** — the first write's authority survives, so a second presentation can still act | the recovery claim in §2 is **narrowed to "reread works", not "authority is re-established safely"** |
| R4 | **transaction atomicity depends on an unchecked connection setting** — with an autocommit connection, a boundary the caller believes it rolled back is committed | §3's evidence does not cover this; the gate never exercises autocommit |
| R5 | **reconcile does not require full typed-evidence equality** | the report's §2 "recovery" claim is wider than the code |

### What the review confirmed as genuine progress

- canonical ticket-digest comparison;
- the `CLAIMED → DISPATCHED` transition;
- exact committed replay, with the original boundary id and timestamp;
- thread confinement of the custody guard;
- opcodes 22–26 implemented rather than stubbed.

### What this means

D-G3-01 stays **open**. The next closure attempt must fix R1–R5 first, and the report must
be written *after* those fixes are independently verified — not before. The two full
regression runs recorded above were green, and they were green while R1 was exploitable;
that is the clearest evidence available that a green suite is not a closure argument.
