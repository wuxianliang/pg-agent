# V29 G3 conformance matrix

**Verdict: every G3 stage has a gate that runs in this repository and passes, with the
frozen G1 and G2 evidence unchanged — but the stage plan is not fully satisfied.** Read
this matrix as "the gates are green and the deviation is named", not as "the plan was
delivered as written". **D-G3-01 was split on 2026-12-20 after three rejections**: `01a` is
the engineering half (the failure-monotone export contract — rejected by a fourth review on
2026-12-20, then fixed in `b4071aa` with the attempt-4 evidence in `9465c07`, then
**rejected by the fifth and sixth reviews**; the seventh candidate `a009eee` was independently reviewed on 2026-12-21 with no new ABI counterexample; the required evidence presentation and A4 lane were then repaired in `794c9f7`, and re-review plus final documentation confirmation at `47d330b` accepted both A and B) and `01b` is the wording half (accepted after the required wording fixes were applied). Custody is claimed only on the
named trusted path, with PostgreSQL deciding durable authorization and uniqueness; see the
claimed scope, its assumptions and its nine non-claims in
`docs/reviews/v29-g3-deviation-ledger.md`. G3 does not claim G4.

| item | value |
|---|---|
| gate sequence | G3-S0 … G3-S8 (9 stages, 24 gates) |
| accepted cases | 1006 |
| acceptance command | `.venv/bin/python v29/exec/accept.py` |
| regression command | `.venv/bin/python tools/check_g3_regression.py --through G3-S8` |
| applied chain | `1,2,3,4,5,7,8` with the wasm hole at 6 unmarked |
| frozen G1 | `migration_accept=pass_green`, `vectors_pass=5`, `execution_sha256=f931811e…` |
| frozen G2 | `g2_accept=pass`, `g2_evidence=pass` |

## 1. Stage rows

| stage | gate(s) | cases | what it proves |
|---|---|---|---|
| S0 | `test_g3_contract.py` | 97 | the frozen contract: 18 entrypoints with their grant matrix, the five byte-frozen evidence files, the closed disposition set, the replay rule, the nine FFI negatives, and a nine-stage gate sequence in which every stage names runnable gates |
| S1 | `test_g3_toolchain.py`, `test_g3_native_probe.py` | 25 + 35 | Rust 1.96.0 pinned and built `--locked --offline`; the callback protocol is proved in-process: reentrancy refused with a code, thread affinity, panic containment, Python exception conversion, buffer ownership, and the four transaction verdicts |
| S2 | `test_g3_port_manifest.py`, `test_g3_v25_core.py` | 76 + 20 | the V25 core is generated from declared sources, its **76 reference tests pass unchanged**, and the custody hook declares four public functions behind one feature: two observers plus the mint/consume pair. The current surface and its limits are described in the D-G3-01 split section of the ledger, not here |
| S3 | `test_g3_v25_process.py` | 16 | the V25 process crate is vendored with one declared path rewrite; its **68 E2 tests pass**, and the E2 vector file regenerates byte-identically in a throwaway directory |
| S4 | `test_g3_v25_owner.py` | 16 | the V25 owner crate is vendored with two declared rewrites; its **36 E3 tests pass**; the E4A neutral fixture is carried forward byte-identically |
| S5 | `test_g3_registry.py`, `test_g3_sql_role_audit.py`, `test_g3_obligation.py`, `test_g3_pg_ledger.py` | 100 + 16 + 27 + 13 | version 8 applies on top of the kernel; the 18 entrypoints are real; create/replay/conflict, CAS, the closed transition matrix, the compensation budget and the operator/restore authorization all behave; no business role can write obligation state; the ledger port is thin and transactional |
| S6 | `test_g3_native_owner.py`, `test_g3_permit_authority.py`, `test_g3_export_contract.py`, `check_g3_d_g3_01_mutations.py` | 33 + 123 + 74 + 171 | the native owner runtime drives the ledger through callbacks: create precedes claim, a stale claim conflicts without advancing, a lost acknowledgement stays `unknown` and triggers a reconcile reread, and the idle guard flips with the transaction; the permit-rights path and its mutation audit are gated alongside (80 registered mutants killed, 4 independently accepted residual rows) |
| S7 | `test_g3_process_wire.py`, `test_g3_process_security.py`, `test_g3_evidence_units.py`, `test_g3_tool_result.py` | 11 + 13 + 9 + 11 | trusted-root admission is closed by default (absolute, clean, canonical, owned, not group/world writable, regular file, root trusted); evidence is append-only and fsynced with duplicates refused; a tool result is promoted once and recovered without re-running |
| S8 | `test_g3_registry_catalog.py`, `test_g3_seam.py`, `test_g3_end_to_end.py`, `test_g3_evidence.py`, `test_g3_accept.py` | 13 + 30 + 16 + 11 + 50 | the seam translates a closed envelope set and refuses everything else before SQL; one execution crosses seam → service → transition → ledger; the G3 receipt/coverage pair is domain-separated, self-verifying and written 0600 outside version control |

## 2. What G3 reuses rather than rebuilds

| source | how it is used | proving gate |
|---|---|---|
| `v25/core` (76 tests) | vendored verbatim + one declared custody module | S2 |
| `v25/process` (68 tests) | vendored verbatim + one declared path rewrite | S3 |
| `v25/owner` (36 tests) | vendored verbatim + two declared path rewrites | S4 |
| `v24/cordis` E4A fixture | carried forward byte-identically | S4 |
| G1/G2 pipeline patterns | composer + manifest + guard, reused for the exec schema | S5 |

The three vendored crates keep their own test suites, and those suites run in this
repository. That is the strongest reuse evidence available: the behaviour is not
re-implemented, it is re-run.

## 3. Explicit non-claims

G3 does **not** establish any of the following; each belongs to a later gate or is out of
scope by the frozen contract.

- **G4**: session/runtime authority, successor readiness, delivery declaration.
- **Wasm / version 6**: the reserved hole stays unmarked.
- **A full PostgreSQL-backed `LedgerPort` implementation, or an end-to-end permit
  lifecycle through that backend.** Vendored V25 conformance exercises permit-bearing
  Rust flows and S6 exercises the permit-free PostgreSQL callback protocol. The native
  permit path is claimed only on the named trusted path — not as an authority boundary
  against arbitrary in-process code — and its nine non-claims are binding (D-G3-01b).
- **Live provider IO**: no test opens a provider socket.
- **Cross-process crash recovery**: S6 proves the protocol and the reread; a real kill
  matrix is not part of G3.
- **The §4e.1 Cordis parks** owned by G3/G4 remain `not_run` in the G2 matrix.

## 4. Deviations

See `docs/reviews/v29-g3-deviation-ledger.md`. D-G3-01a/b are accepted; R2/F7 is closed
only within the private trusted-clock contract whose maximum-`1000 ppm`-rate-error,
no-forward-step and lease-provenance assumptions are premises rather than universal
guarantees. This does **not** close overall G3: the full-scope closeout rows GC-05
through GC-11 remain open in
`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md`.

## 5. Reproduce

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8   # every stage + frozen G1/G2
.venv/bin/python v29/exec/accept.py                             # the G3 profile and its receipt pair
```
