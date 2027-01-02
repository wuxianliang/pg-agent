# V29 G1 closed-vector candidate

> **Governance note (2026-12-16):** owner/signoff/authorization wording in this README and linked review documents is historical evidence terminology, not a permission gate for current local experimentation. Direct user instructions are sufficient. Do not create or require activation records, immediate confirmations, exact path authorization, or authorization digests. See `docs/plans/v29-personal-governance-reset-2026-12-16.md`.

This package implements the G1 migration, evidence, seam, contract, and scratch acceptance machinery described by `docs/plans/v29-g1-implementation-plan-2026-12-12.md`. The historical G1S-08 skeleton closeout remains part of the record, but the current semantics of this README are the RP-07/RP-07R v2 closed-vector candidate semantics. This package is still not a completed G1 gate by itself.

> **Non-closure:** v2 candidate evidence is not a final G1 gate pass, not independent reviewer PASS, not owner `OG-ACL-REFREEZE-DIGEST`, and not owner `OG-FINAL-G1-SIGNOFF`. It does not authorize production correction: `OG-REAL-TARGET-CORRECTION` remains unauthorized. It does not execute or close G2-G8 and does not close deviations D2 or D4-D10.

## Final frozen-byte closeout evidence record (2026-12-22 18:00)

This section is an **evidence-record-only documentation update**. It changes no code and is not itself part of the verified frozen bytes. On frozen HEAD `47deacf`, two consecutive complete closeout runs passed:

- run A `g3-closeout-final-20261222T1800-a`: receipt digest `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`; coverage digest `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`;
- run B `g3-closeout-final-20261222T1800-b`: receipt digest `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`; coverage digest `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`.

The two runs bind exactly the same `final_head`, HEAD tree digest, and tracked working-tree source digest. Each passed regression `24 gates / 1213 cases`, aggregate composition `19/19`, and vector partition `pass=21 / not_run=0 / deferred=2`. Run B's coverage rows are GC-01 through GC-11 all `pass`. Accordingly, GC-09/GC-10/GC-11 are active `pass`, and overall G3 may be stated as **full-scope closeout evidence complete for frozen HEAD `47deacf`**.

This evidence status does not widen the technical claims: it does not imply G4/G5 readiness, exactly-once external effects, multi-host/cross-host behavior, universal clock agreement, independent lease provenance, live provider/network IO, hostile-native-caller resistance, or a general-purpose PostgreSQL `LedgerPort`. Because the present documentation-only delta changes tracked bytes, the resulting new HEAD `298279b` received two consecutive verification closeout runs; the final private receipt/coverage pair for the post-documentation tree is bound to HEAD `298279b`; the `47deacf` pair remains the prior record. Earlier stage-by-stage passages that describe preliminary implementation, `not_run`, or final-closeout-pending status are point-in-time history; the active closeout status is defined by this record and the closeout matrix's required rows, while the scoped production qualifiers remain unchanged.

## G1-R candidate addendum

The signed G1 historical result is recorded in `docs/reviews/v29-g0-signoff-package.md` §8. G1-R does not rewrite that signoff or the signed v2 receipt/coverage bytes. It adds a data-driven migration catalog, sparse version policy, versioned stub policy, frozen G1 registry profile, and an explicit v3 evidence profile for future candidates.

- Default `python -m v29.migrations accept` remains the G1 historical profile: versions 1–5, five ledger rows, deferred `0006_wasm`, and v2 receipt/coverage.
- `python -m v29.migrations accept --profile g1-r` runs the same scratch acceptance path but emits v3 receipt/coverage with `profile=g1-r` and v3 domain-separated digests.
- The G1 vector runner always uses the frozen G1 registry profile; a live registrar that adds version 7 cannot change the five closed-vector results.
- `v29/tests/test_session.py` now uses the G4 runtime structural profile by default (no direct DB/provider/network/process connection shape); `--profile g1-r` uses the same structural profile and `--profile g1-inert-archive` retains the historical inert AST check.
- `v29/cordis/ports.py` now declares pure `CordisCommandPort`, `CordisQueryPort`, `CordisDriverPort`, and `CordisSessionCommandPort` protocols. They hold no connection and grant no table-write authority.

G1-R is a candidate mechanism revision, not a new gate pass, not G2 implementation, and not authorization to modify frozen G0/G1 artifacts.

## Current vector and coverage semantics

- The owner-approved G1 closed-vector set is exactly `AM-MIG-001`, `AM-MIG-002`, `AM-SEARCHPATH-001`, `ES-CANON-001`, and `ES-VERSION-001`. In the current v2 candidate evidence, exactly those five vectors are executable and passed, so `vectors.pass=5`.
- The remaining 43 coverage rows remain `vector_result=not_run`. The eight `g1_partial` rows (`AM-CROSSLAYER-001`, `AM-ROLE-001`, `AM-WRITER-001`, `ES-CONFLICT-001`, `ES-REPLAY-001`, `ES-STALE-001`, `RR-003`, `TM-GATE-001`) and the 35 `later_gate` rows must not be described as vector passes, even when a static, fixture, or partial check passed. The coverage partition remains 5 `g1_in_scope` / 8 `g1_partial` / 35 `later_gate`.
- The v2 coverage semantics are `vector_execution=closed_set_executed` with verdict `closed_vectors_pass` when the closed set passes and every blocking check passes. The v2 receipt verdict `pass_green` is only candidate closed-vector evidence for the exact artifact bytes and private evidence identity it binds; it is not final gate approval.
- `vectors_pass=0` in no-network test output or in the static preflight hygiene line means only that those static/gateless surfaces award no vector credit. It does not contradict the final `python -m v29.migrations accept` output of `vectors_pass=5`.
- Public evidence may contain statuses, counts, and hashes. It must not contain DSNs, passwords, ports, socket paths, data-directory paths, provider keys, Authorization values, prompts, model content, reasoning, or key material.

## Doctor

Run from the repository root:

```bash
uv run --frozen python -m v29.cli doctor
```

`doctor` is gateless and non-connecting. It validates that `v29`, `v29.cli`, and `v29.migrations` import, that the frozen G0 baseline and companion digests match, and that the inspected process environment contains no PostgreSQL DSN or provider credential. It does not connect to PostgreSQL, create a scratch cluster, apply SQL, write receipts, or count a vector pass.

Doctor exits `0` only when imports, the freeze baseline, and the environment are clean. It exits `1` when an import fails, a freeze digest drifts, any `PG*` variable or PostgreSQL DSN is present, or a provider credential is present. Doctor prints variable names, never secret values.

Before running doctor or the aggregate, unset `DATABASE_URL`, every `PG*` variable, and provider credentials without printing their values. One Bash pattern is:

```bash
while IFS= read -r name; do
  case "$name" in
    DATABASE_URL|PG*|POSTGRES_DSN|POSTGRES_URL|POSTGRESQL_DSN|POSTGRESQL_URL|*_POSTGRES_DSN|*_POSTGRES_URL|*_POSTGRESQL_DSN|*_POSTGRESQL_URL|*_DATABASE_URL|API_KEY|AUTHORIZATION|BEARER_TOKEN|TOKEN|STEPFUN_CODING_PLAN_API|*_API_KEY|*_API_SECRET|*_AUTH_TOKEN|*_ACCESS_TOKEN|*_REFRESH_TOKEN|*_ID_TOKEN|*_TOKEN|*_CLIENT_SECRET|*_SECRET|*_SECRET_KEY|*_PASSWORD|*_PRIVATE_KEY|*_CREDENTIAL|*_CREDENTIALS|*_AUTHORIZATION)
      unset "$name" ;;
  esac
done < <(compgen -e)
```

## Acceptance and test entry points

Run from the repository root. The freeze-baseline precondition is:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
```

The install/import/doctor commands are:

```bash
uv sync --frozen
uv run --frozen python -c "import v29, v29.cli, v29.migrations"
uv run --frozen python -m v29.cli doctor
```

The no-network static/fixture test entry points are:

```bash
uv run --frozen python v29/tests/test_seam.py
uv run --frozen python v29/tests/test_session.py
uv run --frozen python v29/tests/test_session.py --profile g1-r
uv run --frozen python v29/tests/test_v25_port_conformance.py
uv run --frozen python v29/tests/test_evidence_store.py
uv run --frozen python v29/tests/test_artifact_paths.py
uv run --frozen python v29/tests/test_g2_registry.py
```

`v29/tests/test_g2_registry.py` is the G2 Stage-0 gate for the sparse migration registry. Its static half asserts the profile shapes, the reserved hole and the dependency edges; its live half runs `accept --profile g2` against a scratch PostgreSQL 18.4 cluster the same way `test_contracts.py` runs the G1 acceptance. A missing or wrong-major PostgreSQL is reported as `not_run`, not as a pass.

`uv run --frozen python v29/tests/test_contracts.py` first performs the contract/receipt/coverage static checks and then enters migration acceptance. `uv run --frozen python -m v29.migrations accept` is the default G1 public apply entry; `--profile g1-r` selects the explicit G1-R v3 evidence profile. Both use the same orchestrator and ScratchCluster. Do not substitute another runner, environment switch, or database driver.

`uv run --frozen python v29/tests/test_g1_vector_runner.py` is the independent vector gate for the owner-approved closed-vector set. It is separate evidence from the static/gateless tests. Its printed `execution_sha256` is a local summary digest of the runner-output JSON; it is not the canonical domain-separated `vector_execution.execution_digest` recorded in the receipt/coverage evidence.

`uv run --frozen python v29/tests/test_forward_correction.py` is the forward-correction acceptance entry for the scratch-only legacy default-ACL correction path. It is not production correction, does not authorize `OG-REAL-TARGET-CORRECTION`, and is not part of the §11 aggregate below. Do not describe it as having run in an aggregate unless that aggregate log actually contains it.

## §11 acceptance commands

The full §11 aggregate shape is unchanged and is:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py \
&& uv run --frozen python -m v29.cli doctor \
&& uv run --frozen python v29/tests/test_contracts.py \
&& uv run --frozen python v29/tests/test_seam.py \
&& uv run --frozen python v29/tests/test_session.py \
&& uv run --frozen python v29/tests/test_v25_port_conformance.py \
&& uv run --frozen python v29/tests/test_evidence_store.py \
&& uv run --frozen python v29/tests/test_artifact_paths.py \
&& uv run --frozen python -m v29.migrations accept
```

The independent vector-runner gate and the forward-correction acceptance entry are separate commands and must be reported separately when run. They are not retroactively part of this aggregate shape.

In §11 acceptance semantics, exit `0` is the command-specific pass, exit `1` is `fail_red` or a static failure, and exit `2` is `not_run` because PostgreSQL 18 is unavailable or has the wrong major version. Exit `2` leaves the live half `not_run` and blocks green closeout; a static failure is exit `1`, not exit `2`.

The migration acceptance runner and vector evidence runner use private scratch PostgreSQL 18 clusters. Scratch data directories are runtime output, are not committed, and are destroyed with verified shutdown/cleanup proof. Receipt and coverage files under `v29/.scratch/receipts/` are private mode-`0600` evidence and remain untracked.

## G2 Stage 0: sparse migration registry

The migration registry is a **registered set plus explicit dependency edges**, not a contiguous `1..5` sequence. The reserved-hole policy keeps `0006_wasm` (version 6) reserved and never a prerequisite of a later gate; G2 registers version 7 (`0007_cordis_kernel`, `v29/cordis/schema_v2.sql`, `cordis` domain, `depends_on=(1,2,3,4,5)`) on top of the prefix.

Two registry profiles exist and are independent:

| profile | required versions | purpose |
|---|---|---|
| `g1` | `1,2,3,4,5` | frozen §8.1 static preflight and G1 baseline view; never includes version 7 |
| `g2` | `1,2,3,4,5,7` | sparse acceptance: version 6 stays an unmarked hole, version 7 applies on an explicit dependency edge |

`python -m v29.migrations accept` and `accept --profile g1-r` are unchanged: they load the `g1` registry view, so every signed G1 artifact, digest and closed-vector result is byte-identical.

```bash
uv run --frozen python -m v29.migrations accept --profile g2
```

`accept --profile g2` runs on a private scratch PostgreSQL 18.4 cluster. After apply/replay, catalog validation, inventory capture and cleanup proof, it serially executes the eight frozen G2 gates (kernel, install, pin, inverse, events, debt, concurrency, operator) with a scrubbed child environment, captured output, finite timeouts and no retry. It reports:

- `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass ...` on success;
- `g2_evidence=pass run_id=<uuid> gates=8 cases=2585 receipt_digest=<digest> coverage_digest=<digest> matrix_row_set_digest=<digest>` after the validated evidence pair is written and re-read;
- `g2_accept=not_run` (exit `2`) when PostgreSQL is unavailable before a validated green evidence set, with no remaining gate subprocess and no G2 evidence artifact;
- `g2_accept=fail` (exit `1`) with a public-safe `error_type`/`reason` on any static, apply, replay, catalog, gate, validation, cleanup or storage failure.

The G2 artifacts use the distinct schema IDs `v29-g2-receipt-v1` and `v29-g2-coverage-v1` under their own digest domains; the G1 validators are not parameterized. Both documents are validated in memory before any write, written only through the existing private JSON writer as new mode-`0600` files in a mode-`0700` untracked `v29/.scratch/receipts/` directory, then re-read and revalidated. Raw gate stdout/stderr, DSNs, socket paths, credentials and model payloads are not copied into the artifacts. Coverage binds only the marked matrix row-set digest, not the whole matrix file, so evidence prose cannot create a digest cycle.

The Stage-0 statement that version 7 was a comment-only marker is historical. Current version 7 is the manifest-bound 174-function Cordis port plus the frozen `debt_resolve` replacement. A green B7 receipt proves migration acceptance and evidence generation only; matrix-derived coverage still contains `partial` and `not_run` rows, all §4e.1 parks remain visible, and **G2 is not closed**. The 2026-12-25 confirmation at HEAD `97b562a` re-ran the eight-gate acceptance and M2/M3 focused gates successfully, but G2-Core and integrated closure remain incomplete; see `docs/reviews/v29-g2-closure-confirmation-2026-12-25.md`.

## G2 cross-coverage v2 closeout (2026-12-25)

Run the independent, no-argument live derivation from the repository root:

```bash
.venv/bin/python -m v29.g2_cross_coverage_v2
```

The runner accepts no caller-selected profile, gate list, artifact path, or history run ID. It executes the fixed serial base + supplemental order with a scrubbed environment, bounded output/timeouts, no retry, source-byte/mode pins, and a newly created base pair. It writes only private mode-`0600` evidence under ignored `v29/.scratch/g2-cross-coverage-v2/`; public output is one closed status line or a closed stage/reason failure. `pass` means successful derivation/publication, not integrated closure.

At committed implementation HEAD `ee377925a0836e09ae96dc42ebcf4d6968d76f7c`, the fresh run `f4ba9b8a-4826-4364-901a-778178ae3db7` produced:

```text
g2_cross_coverage_v2=pass run_id=f4ba9b8a-4826-4364-901a-778178ae3db7 base=2/2/11/7 assessed=9/2/4/7 core_verdict=closed integrated_verdict=incomplete document_digest=961762bb6136678b587850988294dc18c20d08ca62eec80a0838fbbdc2f450c8
```

**G2-Core is closed only under the reviewed Core-v2 scope (9/9 required rows). Integrated G2 remains incomplete.** The two successor parks are scoped `partial`; delivery completion, the outstanding debt-producer matrix, external inverse, and fresh install remain `not_run`. M8 is explicitly deferred and its uncommitted red files are not executed or source-bound. The original full production Driver obligation is not declared complete by the four Core-v2 subclaims.

The normative matrix row digest remains `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`; v1 evidence is preserved. Scope v2 digest is `b360070a05ffe93a3e736ac6eace6f5a4d6f60f876f9ac2f1685e6676a0e0e4b`; source-bindings v2 digest is `aa40c9d552465cd91c5b6a4ce81577ff8692a1d231b06c61dc65525f537f376e`. See `docs/reviews/v29-g2-closure-result-v2-2026-12-25.md` for the base pair, all gate counts/digests, protective regressions, and exact remaining conditions. Pure contract tests run with `.venv/bin/python v29/tests/test_g2_cross_coverage_v2.py` (`73` cases, `62` case IDs).


### M8-R successor-ready scoped status (2026-12-26, non-normative addendum)

`G2-PARK-SUCCESSOR-READY` now has independent 32-lane evidence for the g4r chain: migration 13
`0013_runtime_successor_ready` plus `v29/tests/test_g2_successor_ready.py --live` pass all 32
unique lanes (R01–R28 = 21 B + 7 P; R29–R32 = real competition) with both disposable clusters
(`g4r-upgrade`, `g4r-fresh`) created, destroyed and cleanup-proofed. This is scoped evidence
only and is not a matrix row promotion: `G2-PARK-SUCCESSOR-CREATION` (M8-C, 7 cells) and the
four deferred parks (`G2-PARK-DELIVERY-COMPLETION`, `G2-PARK-DEBT-MATRIX`,
`G2-PARK-EXTERNAL-INVERSE`, `G2-PARK-FRESH-INSTALL`) remain `not_run`/deferred. G2-Core stays
closed 9/9 only under the reviewed Core-v2 scope; integrated G2 stays incomplete at `9/2/4/7`.
M9 is not recomputed by M8-R — old records (binding-set `819a94f1…`, manifest `a308fda9…`) do
not cover this tree, and a separate M9 successor binding revision is required. See
`docs/reviews/v29-g2-closure-m8-r.md`.


## GC-05 additive contract-v2 / schema-v3 / retry-admission SQL core (partial)

The current tree contains the additive contract-v2 SQL/profile core for GC-05 and
now-complete required vector-runner lane evidence. The SQL/profile/ledger core by itself
is not OA/ES vector execution evidence; neither the core nor the completed required vector
batch is a separate G3 pass or a GC-05 pass:

- migration version 10 is `0010_exec_obligation_contract_v2`, depends on `(8,)`, and
  binds composer-generated `v29/exec/schema_v3.sql`; migration version 11 is
  `0011_exec_new_attempt_policy`, depends on `(10,)`, and binds composer-generated
  `v29/exec/schema_v3_retry.sql`;
- the `g3v2` profile applies `1,2,3,4,5,7,8,10,11`; legacy `g3` and `g4` remain
  `1,2,3,4,5,7,8` and `1,2,3,4,5,7,8,9` respectively, and version 6 remains the reserved
  wasm hole;
- schema v3 preserves the step-0008 legacy tables/functions, adds
  `obligation_receipts_v2`, strict canonical render/validate helpers, contract-v2
  response/refusal helpers, and 18 same-signature replacement entrypoints;
- strict canonical validation runs before any SQL `jsonb` cast or normalization and
  rejects invalid UTF-8, duplicate/out-of-order keys, insignificant whitespace, floats,
  exponents, unsafe integers, alternate escapes, lone surrogates and other noncanonical
  bytes; payload digests are over strict canonical payload bytes;
- receipt-bearing write/operator/restore admission uses replay identity
  `(session_user, request_key, method, strict payload digest)`. Exact replay is zero-write;
  method/payload mismatch is zero-write conflict; stale generation/invalid state is
  zero-write stale; malformed/policy/not-found/permission failures are zero-write
  `{v,ok,error}` refusals. `obligation_get` is a read-only authoritative reread that does
  not write or occupy a request receipt;
- operator/restore successful admissions now use the v2 response/receipt shape at this
  SQL layer, but that does **not** close their OA vector semantics;
- production approval/expiry semantics are implemented:
  `v29_cordis.approval_issue`/`approval_get`/`approval_revoke` are real entrypoints,
  boundary admission validates and consumes a live bound approval at the locked admission
  checkpoint, serializing with revoke on the `operator_approvals` row (`already_crossed`
  after consumption). Expiry is evaluated at that checkpoint; wall-clock expiry after a
  successful check does not reverse the admission decision before commit. While admission
  budget remains, `obligation_start_compensation` records invalid approval admission as a
  durable compensation attempt with budget consumption and a committed `approval_invalid`
  receipt.
- production compensation/not-sent/visibility semantics are implemented in schema v3 and
  the PostgreSQL ledger adapter: compensation terminal entrypoints atomically write the
  unique open attempt's terminal state and `settled_at` inside the obligation CAS
  transaction; `start_compensation` rejects compensation-identity reuse as zero-write
  `invalid_args`; `mark_not_sent` durably re-reads execution, boundary and evidence facts
  before allowing `resolved_not_sent`; `classify_visibility`/`reconcile_orphan` use those
  durable facts to produce `resolved_not_sent`, `boundary_committed` or honest `unknown`;
  and `settle` dispatches `known_not_sent` to `mark_not_sent` rather than advancing
  evidence-ready state.
- absent-record not-sent CAS production semantics are implemented narrowly:
  `mark_not_sent`/`reconcile_orphan` may write `planned -> resolved_not_sent` only when
  the obligation is still `planned`, explicit non-empty `expected_version` exactly matches
  the generation re-read under lock, the same transaction holds the obligation row
  lock/CAS, `execution_count=0`, no boundary exists, and no restore/owner-generation
  ambiguity is present. This negative fact shares the obligation-row linearization point
  with the first real `PermitSqlAdapter.claim`; the loser is zero-write and creates no V25
  claim/boundary. Recorded restore epochs and owner-generation-chain gaps fail closed as
  zero-write `invalid_state`. The execution-present branch keeps strict evidence
  validation unchanged: the claimed/known-not-sent shape, no boundary, compatible visible
  pre-dispatch evidence, and no contradictory/unreadable evidence or attempt-set ambiguity
  are required.
- migration 11 implements retry admission/redemption as focused production semantics:
  durable `v29_exec.new_attempt_authorizations` plus the internal closed
  `v29-new-attempt-policy/v1` commit API persist the exact canonical next record,
  peer-dedup binding, input/wire-key digests, receipt and replay bytes. The closed
  `PeerDedupDescriptorBindingV1` must match the exact approved process descriptor and may
  select only `reservation` or a required string args field. Admission validates frozen v1
  invoke frames, exact per-attempt reservations, descriptor args shape and canonical args
  byte equality, and checks the selected peer-dedup wire-key decoded bytes exactly across
  attempts; a mismatch is zero-write `Invalid/wire_key_bytes_differ`. Trusted positive
  admission requires a prior `SETTLED/known_not_sent` attempt with compatible visible
  evidence, no boundary/restore ambiguity, unchanged identity/artifact/retry policy and
  explicit `policy_commit=true`; `send_uncertain`, absent evidence, peer-satisfied,
  boundary-present and restore-ambiguous cases do not authorize. Migration 11 is additive:
  frozen legacy chains without the authorization table keep the frozen direct-insert path,
  while attempt>1 ledger claims on `g3v2` must supply obligation CAS inputs before any write
  and then redeem only through the obligation row lock/generation CAS plus same-transaction
  SQL `FOR UPDATE` revalidation,
  exact post-CAS generation matching, execution insertion, and atomic authorization
  `issued -> consumed` consumption.
- the op33 compensation action-edge approval checkpoint is implemented as production-partial
  semantics. The strict closed request contains `approval_ref`, `boundary_ref`,
  `obligation_id`, `run_id` and `compensation_policy_id`; SQL locks the exact approval row,
  validates approval/obligation/run/policy binding, revocation and expiry, and requires the
  approval's `consumed_boundary_ref` to equal the exact action `boundary_ref` (wrong,
  missing or other-boundary consumption fails closed as `approval_already_consumed`). When
  the owner create envelope explicitly carries `approval_ref`, Python/Rust op33 runs after
  revalidation, the first IDLE check and the action-edge clock check but before the fixture
  action/evidence write, then checks IDLE again after checkpoint commit. Expired, revoked,
  wrong-binding, wrong-or-missing consumed-boundary, malformed and unknown results all fail
  closed before action. The checkpoint itself is focused SQL/native evidence rather than
  the vector lane; the separately executed `OA-EXPIRY-002` lane is summarized below.

Focused gate commands:

```bash
uv run --frozen python v29/tests/test_g3_schema_v3.py
uv run --frozen python v29/tests/test_g3_pg_ledger.py
uv run --frozen python v29/tests/test_g3_vector_runner.py
uv run --frozen python tools/compose_cordis_projection.py --check
uv run --frozen python v29/tests/test_settlement_projection.py
uv run --frozen python v29/tests/test_g3_process_wire.py
uv run --frozen python v29/tests/test_g3_tool_result.py
```

The schema-v3/retry-admission gate has 454 cases and is not yet included in the main
regression. After the D-G2-17 successor contract v3, the current full regression is
measured at 26 gates / 1318 cases with aggregate composition 19/19; the earlier
24 gates / 1213 cases remain the historical pre-v3 baseline. Preliminary closeout run `g3-closeout-prelim-20261222T1725` passed at the same 24/1213 and aggregate 19/19; final same-byte double-run evidence is complete for frozen HEAD `47deacf`; verification on the post-documentation HEAD `298279b` is complete. The historical count composition
is: `test_g3_registry.py` has 139 cases (134 after migration-11 wiring, plus 5 op33
approval-checkpoint inventory/ACL cases), `test_g3_pg_ledger.py` has 24 cases, and
`test_g3_native_owner.py` is 45 cases rather than 33 because the op33 approval-checkpoint
lanes added 12 cases. Those op33 native-owner and registry increments explained the
1051→1068 increase. The GC-06-only intermediate projection was 1130 cases:
`test_g3_process_wire.py` had grown from 11 to 72 cases (+61) and `test_g3_toolchain.py`
from 25 to 26 cases after the new v25-process assertion (+1), so `1068+61+1=1130`; that
historical count is retained. The pre-integration GC-07 projection was 1159 cases with
process-wire at 81; that count is also retained. The current accounting uses
`test_g3_process_wire.py` at 92 cases (11→92, +81), `test_g3_tool_result.py` at 31 cases
(11→31, +20), and the same toolchain +1, so the pre-GC-09 projection was `1068+81+1+20=1170`;
that count is retained as history. GC-09 initially brought `test_g3_evidence.py` from 11 to 27 cases
(+16) and `test_g3_accept.py` from 50 to 73 cases (+23), an S8 increase of 39 cases,
making the then-active count 1209; those accept-73/1209 figures are implementation-partial
point-in-time history. Subsequent GC-11 prior-run proof tests brought accept 73→77 (+4),
making the active count 1213 (net +43 over pre-GC-09);
native-owner 45,
registry 139 and independent schema-v3 454 are unchanged.

The independent vector-runner gate has 358 cases and append-only result documents
partitioned as `pass=21`, `not_run=0`, and `not_applicable=2`: `ES-CANON-001`,
`ES-VERSION-001`, `ES-CONFLICT-001`, `ES-REPLAY-001`, `ES-STALE-001`, `OA-ADMIT-001`,
`OA-ADMIT-REPLAY-001`, `OA-EXPIRY-001`, `OA-VISIBILITY-001`, `ES-BOUNDARY-001`,
`ES-OUTCOME-001`, `OA-CLAIM-CAS-001`, `ES-CLAIM-CAS-001`, `ES-RETRY-001`, `ES-RETRY-002`,
`ES-RETRY-003`, `ES-UNKNOWN-001`, `OA-CLAIMED-NO-BOUNDARY-001`, `OA-COMP-NOTSENT-001`,
`OA-APPROVAL-001` and `OA-EXPIRY-002` pass. `OA-CANCEL-001` and `OA-RESTORE-001` remain
the two deferred rows. GC-05 is **pass in the bounded frozen-byte closeout-evidence sense**
on HEAD `47deacf`, while retaining production-scope limits. Operator authoritative-reread /
cancel interaction plus restore checklist / dispatch-reopen semantics outside the required G3
set remain open; the completed frozen-byte binding does not close those out-of-scope semantics.

## GC-06 native real-process owner wiring (2026-12-22, production partial)

The current tree wires vendored `ProcessInvokeExecutor` into `v29_owner_execute` as GC-06
production-partial evidence. This is not a general GC-06 production pass, even though the
frozen-byte closeout-evidence row passes on HEAD `47deacf`:

- optional internal create-envelope `process_invocation={descriptor,args}` selects the real
  process path; absent invocation keeps the legacy deterministic offline fixture fallback
  and does not widen the legacy report shape;
- before ledger/action side effects, the native wrapper validates typed descriptor/args,
  descriptor/input digest and approval/mode binding, per-attempt reservation
  `v25:<execution_id>:<attempt>`, and the reconstructed domain-separated invoke-frame
  digest. Host-local `process_context.trusted_roots` is action-edge context, not durable
  invocation input;
- after create-before-claim, boundary visibility, revalidation, trusted-clock, actual-IDLE
  and optional op33 checks, the real child is spawned exactly once. Interpreter, artifact
  and cwd must be canonical no-symlink trusted-root-contained paths with owner/mode and
  stat/open device+inode consistency; the child receives an exact scrubbed fixed-PATH
  environment and no shell;
- response validation re-decodes the strict frame and checks caps, raw stdout digest,
  observation digest/wire hash and external-IO count. Evidence records carry classification,
  metadata, digests and cleanup/debt projection, not stdout/response bodies. Unknown is not
  replayed and replay/recovery does not spawn a second child.

Focused evidence is `v29/tests/test_g3_process_wire.py` at 92 cases (up from 11; it was 72
at the GC-06-only stage and 81 at the pre-integration GC-07 stage), including real private-fd Python child success, typed application
errors, malformed/extra/capped output, timeout/signal/nonzero-without-valid-frame, cleanup,
spawn-not-started, descriptor and input digest mismatch, artifact tamper, trusted-root
escape/ownership/writability, missing roots, shell-interpreter refusal,
fixed-PATH/PG-environment scrubbing, replay/recovery spawn-count stability, and the later
GC-07 durable-tool-result corruption/recovery-settle lanes and the production recovery-entry
crash-window lanes. GC-06 remains
**production partial**: post-boundary `known_not_sent` ledger representation, complete
replacement-window closure, GC-06 vector lanes, the remaining GC-07 vector/recovery
integration scope and GC-08 follow-on production scope are not closed. The completed frozen-byte
closeout does not widen these production limits.

## GC-07 durable ToolResultRecord lifecycle (2026-12-22, scoped production pass / overall partial)

The current tree also wires the durable ToolResultRecord lifecycle into the real-process
owner path. This is scoped production-pass/overall-partial evidence, not a general full GC-07
production pass:

- after the vendored decoder accepts a response, exact raw response-frame bytes are written
  once to a deterministic execution/attempt/payload-digest-addressed guard-local private
  file. Creation uses `O_EXCL` and mode 0600; file fsync precedes containing-directory
  fsync. There is no overwrite/truncate path. Startup probes the same slot before ledger
  mutation or spawn, so a valid existing slot or corrupt bytes fail closed rather than
  spawning again;
- op31 admits only the closed `tool_result={effect_id,path,local_buffer_digest,outcome,
  response_digest}` metadata addition. Before any SQL write, `record_outcome` rereads the
  exact local bytes outside the database transaction, enforces deterministic filename
  binding, verifies raw and semantic digests/outcome, and applies the v25 strict response
  depth/key/error-profile rules. Only exact agreement writes evidence, the outcome receipt
  and the deterministic pending ToolResultRecord in the same op31 transaction;
- success stores normalized canonical semantic JSON; typed error stores exact canonical
  semantic bytes. The raw transport frame remains guard-local exact evidence authenticated
  by `local_buffer_digest`; the public outcome digest authenticates the semantic body used
  by settlement projection. Missing or mismatched bytes are never synthesized into success;
- settlement revalidates the exact guard-local bytes outside the transaction immediately
  before the settle callback. The settle transaction atomically flips the pending row to
  settled; non-pending state conflicts and rolls back;
- `recover_tool_result` never reruns the child. If the PostgreSQL row is missing and valid
  local bytes exist, recovery promotes them exactly once to pending; repeated recovery is an
  exact replay; post-outcome pending rows can finish through the ordinary settle path. Local
  missing/corrupt bytes, filename/content/metadata digest mismatch or effect mismatch produce
  quarantine plus deterministic residual debt rather than success.

Focused evidence is `v29/tests/test_g3_tool_result.py` at 31 cases plus the 92-case
`v29/tests/test_g3_process_wire.py` gate, covering private exact-byte durability,
duplicate-write refusal, corruption authentication refusal, strict decoder parity,
deterministic path binding, crash-before-PG exactly-once promotion/replay, typed-error exact
semantic bytes, post-outcome recovery-settle, op31/settle-window corruption refusal,
startup fail-closed/no-respawn, restore/recovery-settle and quarantine/debt lanes.

GC-07 is now **scoped production pass / overall partial**. `NativeOwnerExecute.recover` is
the production restart/recovery entry, and the two crash-window lanes in the integration
section below are evidence-backed production pass. Crash-before-op31 recovery still only
promotes the ToolResultRecord rather than reconstructing missing outcome receipt or
settlement from guard-local evidence, and the complete owner reconciler/worker loop is not
closed. General provider/model response shapes, GC-07 vector lanes, multi-host/cross-host
durability and broader production-shape coverage remain open. The frozen-byte closeout pass does
not widen this production-partial verdict; post-documentation verification is a separate
evidence-binding step.

## GC-08 additive Cordis settlement projection (2026-12-22, scoped production pass / overall partial)

The current tree also contains additive migration version 12
`0012_cordis_settlement_projection_v2`, depending on `(7, 8)` and binding
composer-generated `v29/cordis/schema_v3_projection.sql` through
`v29/cordis/guarded_projection_manifest.json`. The separate `g4v2` profile applies
`1,2,3,4,5,7,8,9,10,11,12`; legacy `g3`/`g4` profiles, frozen
`v29/cordis/schema_v1.sql`/`schema_v2.sql`, and the version-6 wasm hole are unchanged.
Unknown-version probes now use unregistered version 13 (`0013_unknown`).

`v29_cordis.advance_v2` is a narrow versioned writer. `v=1` delegates to frozen
`v29_cordis.advance`; `v=2/class=not_sent` accepts only the closed `{kind,request_key}`
body, exact claimed token and matching model/tool kind, then writes terminal `not_sent`
with null outcome/outcome digest. `not_sent` is therefore a versioned additive
completion, not a direct runtime write into frozen `v29_cordis.effects`/`runs`:
`v29/runtime/cordis_sql_driver.py`, `v29/runtime/settlement_projection.py` and worker code
have no direct INSERT/UPDATE path to those tables, and settlement-terminal mutation goes
only through `advance`/`advance_v2`. Receipts use existing `v29_cordis.requests` exact replay/conflict
semantics; stale tokens, kind mismatch, closed-shape violations and conflicting payloads
fail closed.

The runtime projection writer runs only after a committed V25 settle receipt exists. It
re-reads settle/outcome/execution/obligation/effect facts and validates identity,
visibility, artifact/input digest, ticket/fence, settlement state and claim alignment.
`send_uncertain` projects through frozen v1 `unknown`; `known_not_sent` projects through
`advance_v2`. `responded_ok` and `responded_error` remain fail closed (`not_run` or
refusal) when the exact settled ToolResultRecord is absent, noncanonical,
digest/shape-mismatched, or lifecycle-misaligned. GC-07 now supplies one normalized
production-shape row from the real process path. The integration section below records scoped real-process
`responded_ok`/`responded_error` lanes that project to terminal `succeeded`/`failed`; the
full general lifecycle and all-provider scope remain open, and success/failure must never be
fabricated when that chain is not exact.

Worker recovery is projection-first. A claimed effect whose V25 settle fact already
committed is recovery-only: it is projected or exactly replayed from durable facts and
never re-sent as external IO. If the fact chain cannot be proved the worker fails closed
or leaves recovery pending; legacy non-projection mode also no longer rewrites
`known_not_sent` as model/tool failure. Focused evidence is the 130-case
`v29/tests/test_settlement_projection.py` gate plus the composer exact-byte check; the gate
was 100 cases at the pre-integration writer stage and 92 cases at the initial GC-08-only
stage, and those historical counts are retained. It includes manually seeded exact-record
evidence, a GC-07 normalized production-shape row, and two real `g4v2` process lanes whose
`responded_ok`/`responded_error` outcomes project to terminal Cordis `succeeded`/`failed`.

GC-08 is **overall production partial**, with scoped production-pass lanes. The current
measured main-regression total is **24 gates / 1213 cases** with aggregate composition **19/19** (preliminary closeout passed; final same-byte double-run is complete for frozen HEAD `47deacf`; post-documentation verification is complete on HEAD `298279b`),
the independent schema-v3 gate is
454 cases, and the vector partition is `pass=21` / `not_run=0` / `not_applicable=2`. The
GC-08-relevant OA/ES lanes `ES-UNKNOWN-001`, `OA-CLAIMED-NO-BOUNDARY-001` and
`OA-COMP-NOTSENT-001` now pass, but that does not close GC-08 in production-scope terms; the remaining
GC-07 general-shape/vector scope and broader GC-08 production scope remain open. The frozen-byte
closeout-evidence row passes on HEAD `47deacf` without closing those production gaps.

## GC-07/GC-08 scoped production integration evidence (2026-12-22)

The newest scoped lanes are evidence-backed **production pass** for their exact scope only.
They do not close the broader production scope of GC-07/GC-08:

- `NativeOwnerExecute.recover` is the production restart/recovery entry. It authenticates the
  digest-addressed guard-local response and invokes `ledger.recover_tool_result`; it does not
  enter process preparation, spawn or rerun a child. Non-IDLE, closed or autocommit connections
  are refused, and commit failure remains `Unknown` rather than a retried external effect.
- Crash-after-child-before-op31: rollback before the op31 commit leaves exactly one local
  digest-addressed response, zero PostgreSQL tool-result/outcome/evidence rows and spawn count
  one. Startup fails closed as `tool_result_recovery/durable_tool_result_exists`; production
  recovery returns `Promoted`, creates exactly one pending row, repeats as `Replay` without a
  row-count or spawn-count increase, and corrupt bytes return `Quarantined` plus deterministic
  residual debt.
- Crash-after-op31-before-settle: rollback before the settle commit leaves a durable pending
  ToolResultRecord and visible outcome receipt with execution `RECEIPTED` and no settle receipt.
  Production recovery uses the ordinary settle path, returns `Settled`, writes exactly one
  settle receipt, advances execution to `SETTLED`, and keeps spawn count at one.
- Two real `g4v2` lanes use production `SessionAPI` and the frozen model→tool successor to claim
  a real `tool_call` effect, then execute a real private-fd Python child exactly once through
  `NativeOwnerExecute(process_invocation)`. `responded_ok` stores normalized production shape and
  `responded_error` stores exact canonical semantic bytes; both records settle with aligned
  effect identity/digests. `SettlementProjectionWriter` accepts direct input-digest equality or
  deterministic invoke-frame rebuild/recompute, then projects the lanes to terminal Cordis
  `succeeded` and `failed`. Projection does not spawn, repeats as exact replay, and never
  double-writes terminal state.
- Focused counts: `test_g3_tool_result.py` remains 31, `test_g3_process_wire.py` is 92,
  `test_settlement_projection.py` is 130, `test_g3_pg_ledger.py` is 24, and
  `test_g3_contract_v2.py` is 100.

Thus the recovery-entry/pending-promotion/pre-settle-recovery lanes are scoped GC-07
production pass, and the real-process responded lanes are scoped GC-08 production pass.
Overall GC-07/GC-08 remain production-partial pending general provider/model body shapes, vector
lanes, the complete owner reconciler/worker loop and multi-host scope. Completion of the frozen-byte
closeout rows does not close those production-scope gaps; post-documentation verification is a
separate evidence-binding step.

## GC-09 closeout evidence binding (2026-12-22, pass / final frozen-byte binding)

The current tree adds additive `v29-g3-closeout-receipt-v2` /
`v29-g3-closeout-coverage-v2` and `v29/exec/accept.py --closeout`. The v2 receipt binds
run/verdict/start/finish, final HEAD, the HEAD tree digest, the tracked working-tree source
digest, Python/Rust/PostgreSQL/platform environment, the complete `g4v2` applied chain
`[1,2,3,4,5,7,8,9,10,11,12]` with reserved hole `6`, S0–S8 stage counts, full regression
gates/cases/aggregate result/terminal digest, vector manifest SHA/summary digest/runner SHA
plus required/deferred/pass/not_run counts, schema_v3/settlement_projection/tool_result/
process_wire focused terminals, both composer checks, artifact hashes, cleanup proof and a
domain-separated receipt digest. Coverage fixes GC-01..GC-11 row order and requires closed
status plus non-empty evidence references on every row.

`--closeout` is a live binding path over fresh evidence producers: full regression, the
23-vector runner, four focused gates, two composer `--check`s and an independent disposable
`g4v2` chain apply/destroy cleanup proof. It parses only fresh terminal/JSON evidence,
recomputes HEAD/tree/tracked-source digests before and after the run, and fails closed
without a green pair if any input drifts or any regression/vector/focused/composer/chain
binding is missing, failing or `not_run`. Evidence output is append-only private
`O_EXCL`/0600 under a 0700 directory, is reread byte-for-byte and revalidated after writing,
and same-run-id rerun is refused without altering prior bytes. Public stdout contains only
status/count/digest, not private evidence paths.

Focused evidence is `v29/tests/test_g3_evidence.py` **27 cases** and
`v29/tests/test_g3_accept.py` **77 cases** (73 was the implementation-partial point-in-time
count; accept previously 50). The active measured main-regression total is now
**24 gates / 1213 cases** with aggregate composition **19/19**. The post-implementation-partial code delta is limited to GC-11 prior-run proof tests (accept 73→77, +4) and the pinned Rust environment correction. A real preliminary
`--closeout` live-binding run passed with run id `g3-closeout-prelim-20261222T1725`:
24 gates / 1213 cases, aggregate composition 19/19, vector partition `pass=21` /
`not_run=0` / `deferred=2`, receipt digest
`2d2f3055fa7fcc94f25a1f60a517a3db17d561fabfee0b3df5fd5a35bec0c5bd`, and coverage digest
`a5420b4c370a29ab34a6ecff1e419f7bdea0fac515682f5f49b839059888dadb`. Its coverage rows are
GC-01..GC-10 `pass` and GC-11 `not_run`. That preliminary coverage partition is retained only as point-in-time history. The final frozen-byte evidence is now the two consecutive complete closeout passes on HEAD `47deacf`: A `g3-closeout-final-20261222T1800-a` (receipt `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`, coverage `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`) and B `g3-closeout-final-20261222T1800-b` (receipt `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`, coverage `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`). Both bind identical `final_head`, HEAD tree and tracked-source digests; each passed `24 gates / 1213 cases`, aggregate `19/19`, and vector partition `pass=21` / `not_run=0` / `deferred=2`; B coverage rows are GC-01..GC-11 all `pass`. GC-09, GC-10 and GC-11 are therefore **pass** for frozen HEAD `47deacf`. This documentation delta is evidence-record-only: the post-documentation HEAD `298279b` received two consecutive verification closeouts, and the final private pair for that tree is the HEAD `298279b` verification pair recorded below.

Root `v29/migrations.py` is the controlled catalog/profile exception explicitly allowed by
contract v2. Therefore fresh G2 evidence digests may change with that source even though
the G1 execution SHA is unchanged and the G2 behavioral evidence still passes at
`8 gates / 2585 cases`; do not describe every bound source byte or fresh evidence digest as
byte-frozen.

## G3s slot/phase type layer

G3s is an appended gate segment after G3. It adds **zero DDL**: `v29/cordis/slots.py` is a host-side type layer over the frozen kernel, not a new contribution kind or a new migration. It provides the seven-value phase vocabulary (`driver/input/context/model/tools/gate/output`), the full `slot:<phase>:<stack>` key grammar, manifest/scope constructor checks, fail-closed live ancestry validation, and a read-only projection. `model → model_call` and `tools → tool_call` are the only live mappings in M1–M4; the other five phases are vocabulary-only until G4 freezes their host contract capability.

The frozen kernel remains the authority for contribution addresses, pin freeze, provider retire/drain, inverse and audit. G3s does not implement middleware stacking, dynamic `uses` routing, a reload classifier, a guest `ask` API, or production default runtime components. Direct SQL and hand-built envelopes remain outside the host constructor's trust boundary; a future SQL-enforced layer requires an additive migration (M5).

Gate commands:

```bash
uv run --frozen python v29/tests/test_cordis_slots.py
uv run --frozen python v29/tests/test_cordis_slots.py --live
uv run --frozen python -m v29.cli slots --profile g3
uv run --frozen python -m v29.cli slots --profile g3 --live
```

The live slot gate runs on the legacy G3 scratch chain (`1,2,3,4,5,7,8`); the frozen kernel and the legacy `g1`/`g2`/`g3`/`g4` registry profiles are unchanged. Separate additive `g3v2` and `g4v2` profiles exist for the GC-05/GC-08 successors described in this README and are not the G3s live profile. The static CLI mode does not connect to PostgreSQL. `--live` is explicitly opt-in and read-only: it reads target-selecting libpq environment variables or a PostgreSQL DSN environment variable when supplied, otherwise it creates a temporary scratch PostgreSQL 18.4 cluster, applies the selected registry profile, projects existing `contributions/pins`, and destroys the cluster with cleanup proof. Before projecting it verifies that the target migration ledger matches the requested profile and uses a read-only session. It prints a stable JSON projection and never prints a DSN, socket path or credential.

The G3s contract note is `docs/reviews/v29-g3s-contract-note.md`; the acceptance matrix and accepted scope limits are `docs/reviews/v29-g3s-conformance-matrix.md` and `docs/reviews/v29-g3s-deviation-ledger.md`.


## G4 Agent Run

G4 adds **version 9** (`0009_runtime_agent_run`, domain `runtime`, file
`v29/runtime/schema_v1.sql`, explicit dependency edge `(5, 7, 8)`) and the legacy
`g4` registry profile. The legacy applied chain is `1,2,3,4,5,7,8,9`; version 6 stays
the unmarked wasm hole. G1/G2/G3 profiles keep their existing version sets and
digests. The later GC-08 increment adds a distinct `g4v2` profile
(`1,2,3,4,5,7,8,9,10,11,12`) without rewriting this legacy G4 acceptance profile.

The G4 implementation is a port, not a second runtime:

- V24 `48_session.sql` / `47_verbs.sql` supply the outer session lock order,
  replay-before-domain-write, binding update, terminal-successor transaction
  and poll/wait wake shape.
- V27 `session/models.py` / `session/api.py` supply the closed session/cursor
  value types, exact-Unicode session-id helper and cursor decision table.
- V27 `runtime/terminal_barrier.py` supplies the six-stage order; the durable
  authority is the existing `v29_cordis.successor_readiness` table plus
  `barrier` effects.
- The model/tool loop remains the frozen G2 `v29_cordis.advance` / `run_delta`
  implementation. G4 does not add a second loop writer.
- `v29/runtime/gateway.py` reuses the V25 outcome vocabulary from
  `v29/exec/seam.py::V25_OUTCOME_MAPPING`; no live provider or process is used
  by the G4 gates.
- G4 adds no new `v29_cordis` table and no second receipt store. It adds
  V24-compatible additive `runs` columns and G4 functions owned by
  `v29_cordis_executor`, guarded by
  `v29/runtime/guarded_ddl_manifest.json`.

Gate commands:

```bash
.venv/bin/python v29/tests/test_agent_loop.py
.venv/bin/python v29/tests/test_agent_loop.py --live
.venv/bin/python v29/tests/test_terminal_barrier.py
.venv/bin/python v29/tests/test_terminal_barrier.py --live
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

The G4 gates cover the single session → run → model/tool → terminal loop,
replay/conflict, cursor/wait, final/model-failure/budget-exhausted terminals,
unknown and blocked_unknown, the six-stage barrier, digest recomputation,
blocked debts, teardown uncertainty, terminal successor linearization and the
event-mode/barrier boundary. The G3 regression must also stay green on every
G4 stage; it includes the 19-item aggregate (15 G3 items plus the four G4 gates,
added so a G3-side change cannot silently break G4) plus the frozen G1 vector result and
the G2 behavioral evidence.

**G3 baseline qualifier.** Restating the baseline must keep this qualifier:
the G3 gates were green at the last completed full regression; the current integration tree
measured regression total is 26 gates / 1318 cases with aggregate composition 19/19 after
the D-G2-17 v3 contract gates, with
the preliminary closeout passing and the final same-byte double-run complete for frozen HEAD `47deacf`; post-documentation verification is complete on HEAD `298279b`, and the G1 `execution_sha256` unchanged. G2 is a behavioral invariant here: contract v2 permits a
controlled catalog/profile exception in root `v29/migrations.py`, so a fresh G2 evidence
digest may change with that source while `g2_accept=pass`, `g2_evidence=pass`, and
`8 gates / 2585 cases` must remain green. D-G3-01 was **split** on 2026-12-20 after a
fourth independent review rejected the engineering half, then fifth and sixth reviews
rejected subsequent candidates on 2026-12-21. The evidence-presentation findings were repaired
in `794c9f7`; re-review accepted A / engineering, and the original reviewer gave final B /
documentation acceptance after the status-sync fixes in `47d330b`. Both halves are accepted,
but an end-to-end permit lifecycle through a general-purpose PostgreSQL
`LedgerPort` is not claimed. Overall G3 full-scope closeout evidence is complete for frozen
HEAD `47deacf`; GC-09/GC-10/GC-11 are pass, while GC-05 through GC-08 retain scoped
production qualifiers. Post-documentation verification is a separate evidence-binding step.
In particular, additive
schema_v3/migrations 10+11/`g3v2` are only a partial contract-v2 SQL/profile core with
production approval/expiry, compensation/not-sent/visibility, absent-record not-sent CAS,
retry-admission/redemption and op33 compensation action-edge approval checkpoint
semantics; migration 12/`g4v2` settlement projection has evidence-backed scoped
production-pass lanes but remains GC-08 overall-partial evidence. Required vector execution is now complete for the G3 required set: all
twenty-one required lanes pass, including `OA-EXPIRY-002`, with two rows deferred
(`pass=21` / `not_run=0` / `not_applicable=2`). GC-05 is pass in the bounded frozen-byte
closeout-evidence sense on HEAD `47deacf`; operator and restore vector semantics outside the
required G3 set remain open. GC-06 is
production partial only: optional `process_invocation` wires descriptor/args and frame-digest
binding through trusted-root admission to exactly one real child with strict response
validation, while the legacy fixture fallback remains when invocation is absent. GC-07
has scoped production-pass recovery lanes but remains overall partial: `O_EXCL`/fsynced
guard-local exact bytes, closed op31 metadata, exactly-once pending promotion,
same-settle-transaction pending→settled and no-rerun recovery/quarantine are implemented on
the real-process owner path, and `NativeOwnerExecute.recover` covers the two named crash
windows without respawn; however crash-before-op31 recovery does not rebuild the missing
outcome receipt or settlement, complete owner-reconciler/worker-loop integration is absent,
and GC-07 vector/general-shape production scope remains open. GC-08 likewise has scoped
production-pass real-process responded→`succeeded`/`failed` projection lanes but remains
production-partial overall. Their closeout-evidence rows nevertheless pass on
frozen HEAD `47deacf`; GC-09, GC-10 and GC-11 are pass for that frozen byte sequence, and the
post-documentation HEAD `298279b` received two verification closeouts.

R2/F7 is closed only within the private trusted-clock contract; the `1000 ppm` rate bound,
no-forward-step database-clock behavior and lease provenance are premises, not universal clock
or lease-provenance guarantees. The general-purpose PostgreSQL
`LedgerPort` (`revalidate`, `settle`, `reconcile_original` end-to-end) remains a
non-claim. G4 does not change that qualifier and consumes no dispatch permits.

**G4 non-claims.** No live provider IO, no wasm/host import, no general-purpose
`LedgerPort`, no model-originated waiting interaction or active-steer
consumption, no cancel-aware in-flight seal guarantee, no operator
`barrier_resolve`/`run_reconcile`/`run_compensate`/`run_cancel`, no
pending/unknown request-receipt history, no G2 `run_start` effect, and no
LISTEN/NOTIFY subscription. The full list is in
`docs/reviews/v29-g4-conformance-matrix.md` and
`docs/reviews/v29-g4-deviation-ledger.md`. G4's DDL file boundary
(D-G4-01) and G1 probe maintenance (D-G4-02) are recorded there and in the
deep plan.

## M2 Cordis Ports — Real Authority Slice

M2 turns the four pure protocols in `v29/cordis/ports.py` into real, DB-backed
boundaries without changing the protocols or adding a second writer:

- `SqlCommandPort` maps the closed public command wire onto exactly one
  `v29_cordis.advance(uuid,bytea)` call. It covers install/reconcile/dispose,
  canonical/base64 validation, SQL-authoritative identity, replay/conflict,
  deferred responses, rollback and commit-unknown handling.
- `SqlQueryPort` uses an independent `v29_readonly` observer and fixed
  parameterized projections for `command_receipt` and `current_run`. The subject
  is bound from a trusted writer connection; missing and denied results are
  byte-identical. This is not RLS or a general resource ACL.
- `SqlSessionPort` is the production form of the former test-local G4 port. It
  uses six literal SQL statements and reuses the existing SessionAPI/SQL
  binding, receipt, run and event authority.
- `SqlCordisDriverPort` adds a `g4v2`-only prepare/finish bridge. `prepare` performs
  real claim and projection-only recovery handoff; `finish` is explicitly
  legacy/no-V25 and typed-result only. `known_not_sent` is never mapped to
  failure, and projection-only recovery never produces a dispatch.

M2 is scoped: Command, Query and Session are pass within their closed surfaces;
Driver prepare/finish remain partial. It does not close G2/G2-Core and does not
upgrade the normative `G2-PORT-PROTOCOLS` row without an explicit cross-coverage
binding. See `docs/reviews/v29-m2-conformance-matrix-2026-12-24.md` and
`docs/reviews/v29-m2-deviation-ledger-2026-12-24.md`.

Focused gates:

```bash
uv run --frozen python v29/tests/test_m2_port_boundary.py
uv run --frozen python v29/tests/test_m2_command_port.py --live
uv run --frozen python v29/tests/test_m2_query_port.py --live
uv run --frozen python v29/tests/test_m2_session_port.py --live
uv run --frozen python v29/tests/test_m2_driver_port.py --live
```

M2 does not add these gates to the 26-gate / 1318-case protective regression
denominator. The existing G1/G2/G3/G4 baseline remains mandatory.

## M3 First Autonomous Cordis Lifecycle — Dispose

M3 adds the first production lifecycle scanner/driver slice. `CordisDisposeScanner`
uses a verified read-only observer and stable keyset pagination to discover only
persisted `dispose_pending` intent. `CordisDisposeDriver` re-validates the candidate
under the same Cordis G lock used by `advance`, then calls the real writer at most
once. It never writes domain tables directly and never implements a second
lifecycle reducer.

The driver consumes persisted `command_reconcile` continuations or derives a stable
`command_dispose` key from an install-progress plus continuation-chain anchor. It
classifies each step as `idle`, `progressed`, `replay`, `deferred`, `refused` or
`unknown`. Commit-ACK loss discards the writer; recovery uses a fresh read-only
observer and never automatically replays the unknown attempt. M3 is restricted to
one runtime writer identity and same-actor dispose chains; loader-created chains
remain visible but are refused rather than consumed across identities.

Focused gates:

```bash
.venv/bin/python v29/tests/test_m3_dispose_scanner.py --live
.venv/bin/python v29/tests/test_m3_dispose_driver.py --live
.venv/bin/python v29/tests/test_m3_dispose_recovery.py --live
```

M3 covers keyset discovery, zero-write deferral, pin/inverse/debt barriers,
restart, crash-before/after-commit, lost ACK and competing drivers. It does not
implement upgrade, external inverse linkage, fresh `chat_tool` admission or a
blanket G2 close. The M1 cross-coverage v1 gate set remains frozen; M3 evidence is
recorded for a future explicit binding contract rather than silently extending the
current manifest. See `docs/reviews/v29-m3-conformance-matrix-2026-12-24.md` and
`docs/reviews/v29-m3-deviation-ledger-2026-12-24.md`.

## G5 production admission and trust chain

G5 here is the wasm admission fact and the second-authority approval that
consumes it. Version 14 (`0014_wasm_admission`) registers the `pgagent_wasm`
schema, the expected WIT pin, layer-B admission, and the `v29_cordis`
approval writer. Version 13 remains the G4R runtime successor. Version 6 stays
the deferred hole. The unknown-version probe is 15.

`python -m v29.migrations accept --profile g5` applies
`1,2,3,4,5,7,8,9,10,11,12,13,14` on a scratch cluster and proves cleanup. It
does not execute a guest and does not claim an executor.

```bash
uv run --frozen python v29/tests/test_g5_expected_contract.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_admission.py --live
uv run --frozen python v29/tests/test_g5_role_audit.py --live
uv run --frozen python v29/tests/test_g5_approval.py --live
uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live
```

The conformance matrix and the deviation ledger are
`docs/reviews/v29-g5-admission-conformance-matrix.md` and
`docs/reviews/v29-g5-admission-deviation-ledger.md`. G5 does not add these
gates to the G3 protective-regression denominator. No `v29_cordis.requests`
writer was added, and frozen G0/G1/G2/G3/G4 SQL was not edited.

## G5 executor

The admission section above is the historical closeout. It applies versions
through 14, probes unknown version 15, and does not execute a guest. The
executor profile applies `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16` on a scratch
cluster. Version 6 stays deferred. At G5 closeout the unknown probe was 17;
after G8-S WP1 registers version 17 the probe moved to 18, after G5H H1
registers version 18 it moved to 19, after G5H H3-01 registers version 19 it
moved to 20, after G5H H4-00 registers version 20 it moved to 21, and after
G5H WP2 registers version 21 the current probe is 22.
Version 16 adds
SELECT-only association reads for the optional G3/G4 references
(`v29_cordis.effects`, `v29_cordis.runs`, `v29_exec.execution_records`); it
does not create a second authority.
`pgagent_wasm.execute_step(bytea)` runs one guest `step` for an admitted,
approved, and build-bound zero-import component. Each call uses a fresh Store
and a fresh Instance. `_execute_step_native` keeps that name.

This entry does not complete G6 or G7. Production activation is not authorized
and is not enabled. Wall-clock and process RSS are not hard guarantees. The
resolver pin is the binary measured on this Darwin host.

Non-goals: a G6 multi-language pipeline, a G7 host import or query path, a
second ledger or approval authority, edits to frozen G0–G4 SQL, and installation
into the shared PostgreSQL prefix.

```bash
cargo +1.99.1 metadata --locked --offline
cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18
uv run --frozen python -m v29.migrations accept --profile g5
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g5_expected_contract.py
uv run --frozen python v29/tests/test_g5_resolver_pin.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_admission.py --live
uv run --frozen python v29/tests/test_g5_role_audit.py --live
uv run --frozen python v29/tests/test_g5_approval.py --live
uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live
uv run --frozen python v29/tests/test_g5_cbor_profile.py
uv run --frozen python v29/tests/test_g5_executor_registry.py
uv run --frozen python v29/tests/test_g5_executor_role_audit.py
uv run --frozen python v29/tests/test_g5_executor_trust_chain.py
uv run --frozen python v29/tests/test_g5_executor_budget.py
uv run --frozen python v29/tests/test_g5_executor_firewall.py
uv run --frozen python v29/tests/test_wasm_executor.py --live
uv run --frozen python v29/tests/test_g5_g3_g4_integration.py
uv run --frozen python v29/tests/test_g3_registry_catalog.py
python3 docs/designs/v29-g0/validate_g0_artifacts.py
python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py
uv run --frozen python tools/check_g3_regression.py --through G3-S8 --full
```

Cargo runs in `v29/wasm/pgagent_wasm`. The WP6 matrix and ledger are
`docs/reviews/v29-g5-conformance-matrix.md` and
`docs/reviews/v29-g5-deviation-ledger.md`. These gates stay outside the G3
protective-regression denominator.

## G8-S durable run streams (WP1 registration)

G8-S WP1 registers version 17 (`0017_cordis_durable_run_streams`) and the
`g8s` registry profile `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17`. Version 6
stays deferred. At WP1 registration the unknown-version probe was 18; after
G5H H1 registers version 18 it moved to 19, after G5H H3-01 registers version
19 it moved to 20, and after G5H H4-00 registers version 20 the current probe
is 21. The existing `g5` profile remains exactly
through version 16; `g8s` does not add versions to `g1`–`g5`.

Migration 17 installs the stream projection tables
(`run_stream_entries`, `run_stream_producers`, `run_stream_state`,
`run_stream_payloads`, `run_stream_retention`), the six-kind
`run_stream_event_kinds` registry, the `run_stream_closed` marker validator,
the sealed-state predicate, and the minimal `seal_run_stream` helper. The
guard manifest is `v29/cordis/stream_ddl_manifest.json`, and step 17 is
dispatched unconditionally to its own guard. The tables are owned by
`v29_cordis_executor`; `v29_runtime` and `v29_readonly` receive SELECT only,
and PUBLIC has no table or function privilege.

This is an installable schema/ACL contract only. It does not implement WP2
producer CAS/append, cursor/read projection, the terminal trigger, durable text
byte storage, or any production write path. It does not modify frozen
`v29/cordis/schema_v1.sql`, `schema_v2.sql`, `schema_v3_projection.sql`, or the
frozen G2–G5 manifests.

```bash
uv run --frozen python -m v29.migrations accept --profile g8s
uv run --frozen python v29/tests/test_stream_registry.py
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_executor_registry.py
uv run --frozen python v29/tests/test_g3_registry_catalog.py
```

`accept --profile g8s` applies `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17` on a
scratch PostgreSQL 18.4 cluster, proves replay, verifies the stream contract
and registry rows, proves unknown probe 22 rejection, and records cleanup.

## G8-S durable run streams — S0/S4/S6/S7 completion

The G8-S remaining matrix is closed on the same `v29_cordis.events` +
`event_allocator` authority: migration 29 (model text), 30 (terminal seal),
32 (lossy wake hint) and 33 (final-only replacement descriptor). The current
profiles are:

```text
g8s-next        = 1..5,7..25,29,30,32,33
g8-local-agent  = g8s-next + 31
unknown probe   = 34
```

- **S4-full.** `v29/streams/subscriptions.py` adds the shared poller, the
  per-listener 64-frame queue (overflow disconnects instead of blocking the
  writer), and an optional `PostgresWakeSource` on `v29_stream_entry`. The
  step-32 trigger is a fail-open hint: `pg_notify` failures are swallowed and
  the reader always has a poll fallback.
- **S6 final-only.** The step-33 deferred constraint trigger writes one
  `run_stream_model_final` row only when the committed chunk byte sum is
  shorter than the real `runs.result.output.text`. It stores no second text,
  entry, producer sequence or global sequence; the reader projects
  `model_text_final/v1` with `render=replace` together with the terminal marker.
- **S7.** `test_stream_faults.py`, `test_stream_restore.py` and
  `test_stream_performance.py` cover the §9 vectors, cold-copy restore and the
  §10 budgets. `stream_restore_fixture.py` owns the `stop -> copy -> start`
  primitive; `test_stream_cursor.py`'s old S4-min static guard now allows the
  dedicated LISTEN source while still forbidding any publish/write path.

Non-goals remain: no real deletion/R4 reclamation, no PITR/production restore,
no second stream authority or scheduler, no HTTP/SSE/front-end change, no
production enablement and no G8-F claim.

```bash
uv run --frozen python -m v29.migrations accept --profile g8s-next
uv run --frozen python -m v29.migrations accept --profile g8-local-agent
uv run --frozen python v29/tests/test_stream_backpressure.py
uv run --frozen python v29/tests/test_stream_faults.py
uv run --frozen python v29/tests/test_stream_restore.py
uv run --frozen python v29/tests/test_stream_performance.py
uv run --frozen python v29/tests/test_stream_provider.py
```

The closeout matrix and deviation ledger are
`docs/reviews/v29-g8s-conformance-matrix.md` and
`docs/reviews/v29-g8s-deviation-ledger.md`.

## G5H Harness event schema (H1-01 registration)

G5H H1-01 registers version 18 (`0018_cordis_harness_attempts`). Version 6
stays deferred. The existing `g5` profile remains exactly through version 16,
`g8s` remains exactly through version 17, and the `g5h` profile contains the
complete `g8s` chain plus versions 18, 19, 20 and 21 (19 registered by H3-01,
20 by H4-00 and 21 by WP2; see the next sections). The current unknown-version
probe is 22.

Migration 18 (`v29/cordis/schema_v4_harness.sql`) performs only an additive
`CREATE OR REPLACE` of `v29_cordis.event_payload_valid(text,jsonb)`. The
replacement preserves all 15 legacy branches (14 business kinds plus
`receipt`), preserves unknown-kind `ELSE false`, and adds exactly the seven
Harness attempt event kinds (`harness.prepared`, `harness.dispatched`,
`harness.settled`, `harness.unknown`, `harness.inverse_started`,
`harness.inverse_done`, `harness.torn_down`) with closed `exact_keys` payload
shapes and HC scalar types. The guard manifest is
`v29/cordis/harness_ddl_manifest.json`; step 18 is dispatched unconditionally
to its own guard, which pins the SQL bytes, replacement inventory, owner,
fixed `search_path`, PUBLIC revoke, legacy branch preservation, and the step-7
predecessor validator definition digest. The function remains
`v29_cordis_executor`-owned, `LANGUAGE sql IMMUTABLE`, non-`SECURITY DEFINER`,
and has no EXECUTE grantee.

This is an installable schema/validator contract only. It does not implement
`harness_event_append` (H1-02), the append/state machine, an attempt table, a
new allocator or stream writer, debt/effect/pin/readiness DML, inverse
descriptor expansion, or episode snapshot schema (version 19 is the additive
H3-01 step). It does not modify frozen
`schema_v1.sql`, `schema_v2.sql`, `schema_v3_projection.sql`,
`schema_v3_streams.sql`, the G5 executor, or any published 17 manifest/digest.

```bash
uv run --frozen python -m v29.migrations accept --profile g5h
uv run --frozen python v29/tests/test_harness_registry.py
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_executor_registry.py
uv run --frozen python v29/tests/test_g2_successor_ready.py
```

`accept --profile g5h` applies `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21`
on a scratch PostgreSQL 18.4 cluster, proves replay, verifies the executor,
stream, Harness, episode and cleanup debt contracts, proves unknown probe 22
rejection, and records cleanup.

## G5H episode snapshot schema (H3-01 registration)

G5H H3-01 registers version 19 (`0019_cordis_episode_snapshots`) and extends
the `g5h` registry profile to `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19`
(H4-00 later extends it through version 20; WP2 extends it through 21). Version 6 stays deferred, `g5`
remains exactly through version 16, `g8s` remains exactly through version 17,
and the current unknown-version probe is 22. Version 19 depends on 7, 13 and
18.

Migration 19 (`v29/cordis/schema_v5_episode.sql`) is additive. It creates
`v29_cordis.episode_snapshots` with authoritative `state_bytes bytea`,
`state_digest text`, `revision bigint`, stable `snapshot_binding_digest text`,
fiber/epoch identity, and `updated_at`. It does not reuse `committed_view`,
`iterator` or any jsonb column as byte storage. The table enforces the
65,536-byte state limit, digest/byte consistency (domain
`v29.harness.state.v1`), revision non-negativity, binding digest format, and
episode/fiber/epoch consistency through foreign keys; it adds no trigger,
index, schema, role, sequence or allocator.

The only API is `v29_cordis.harness_episode_snapshot_cas(bytea) RETURNS bytea`,
owned by `v29_cordis_executor`, `SECURITY DEFINER`, fixed
`search_path=pg_catalog,v29_cordis,pg_temp`, PUBLIC revoked, and EXECUTE
granted only to `v29_runtime`. The request is canonical JSON with the closed
operations `compare_and_set` and `read`. `compare_and_set` carries exactly
`v, operation, episode_id, fiber_id, episode_epoch, snapshot_binding_digest,
expected_revision, state_bytes, state_digest`; `read` carries exactly
`v, operation, episode_id`. `state_bytes` is standard base64 in the JSON
request. The response is closed to `v, disposition, revision, state_digest,
reason` with dispositions `ok`, `conflict`, `refused`, and `not_found`.
`compare_and_set` locks the episode and snapshot rows, requires a non-closed
episode, matching fiber/epoch and (after the first write) binding digest, and
`revision == expected_revision`; success increments revision by exactly one.
The first `expected_revision=0` inserts revision 1. A mismatch returns
`conflict` with zero writes; closed episodes, binding mismatches, oversized
states, digest mismatches and revision overflow are refused. `read` returns
the authoritative revision and state digest without writing. The guard
manifest is `v29/cordis/episode_ddl_manifest.json`; step 19 is dispatched
unconditionally to its own guard.

This step does not implement inverse/teardown/debt/barrier writers, modify
`harness_event_append`, or edit any earlier SQL, including migrations 17 and
18. It does not modify the G5 executor, HC/HA/HM/HL, or any frozen manifest.

```bash
uv run --frozen python -m v29.migrations accept --profile g5h
uv run --frozen python v29/tests/test_episode_snapshot.py
uv run --frozen python v29/tests/test_episode_registry.py
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_executor_registry.py
uv run --frozen python v29/tests/test_g2_successor_ready.py
uv run --frozen python v29/tests/test_stream_registry.py
uv run --frozen python v29/tests/test_harness_registry.py
uv run --frozen python v29/tests/test_harness_attempt.py
```

`accept --profile g5h` applies `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21`
on a scratch PostgreSQL 18.4 cluster, proves replay, verifies the executor,
stream, Harness, episode and cleanup debt contracts, proves unknown probe 22
rejection, and records cleanup.


## G5H cleanup debt writer (H4-00 registration)

G5H H4-00 registers version 20 (`0020_cordis_cleanup_debt`) and extends the
`g5h` registry profile to `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20`
(G5H WP2 later extends it through version 21; see the next section). Version 6
stays deferred, `g5` remains exactly through version 16, `g8s` remains exactly
through version 17, and the current unknown-version probe is 22. Version 20
depends on 7, 13 and 19.

Migration 20 (`v29/cordis/schema_v6_debt.sql`) is additive and creates no
table, trigger, index, schema, role, sequence or allocator; it leaves the
frozen `v29_cordis.debts` schema and its `cleanup` kind constraint unchanged.
The only API is `v29_cordis.harness_record_cleanup_debt(bytea) RETURNS bytea`,
owned by `v29_cordis_executor`, `SECURITY DEFINER`, fixed
`search_path=pg_catalog,v29_cordis,pg_temp`, PUBLIC revoked, and EXECUTE
granted only to `v29_runtime`. It records `kind='cleanup'`, `state='open'`
debts with `principal=principal_id(session_user)` and
`evidence_ref=left(evidence_digest,128)`; it does not grant direct debt DML.

The request is canonical JSON with exactly `v, episode_id, fiber_id, effect_id,
contribution_id, contribution_seq, reason_code, evidence_digest`. `effect_id`,
`contribution_id` and `contribution_seq` may be null; `evidence_digest` is 64
lowercase hex; `reason_code` is closed to `teardown_failed` and
`cleanup_unknown`. The episode must exist with matching fiber and state
`closing` or `closed`; a supplied contribution must exist and belong to that
episode/fiber; a supplied effect must belong to that episode/fiber and any
derived run must match its owner. The response is closed to `v, disposition,
debt_id, reason` with dispositions `created`, `existing` and `refused`.

Idempotency uses the deterministic id
`md5(episode_id|fiber_id|effect_id|contribution_id|contribution_seq|reason_code)::uuid`
with `INSERT ... ON CONFLICT (debt_id) DO NOTHING` followed by a read. A
repeated request returns `existing` with the same `debt_id`; a resolved or
`accepted_unknown` row is never reopened, and a colliding non-cleanup row is
refused as `debt_conflict`. The guard manifest is
`v29/cordis/debt_ddl_manifest.json`; step 20 is dispatched unconditionally to
its own guard. `v29/runtime/harness_debt.py` implements `CleanupDebtPort`
(`record(item, reason) -> debt_id`) over this function with canonical request
construction, closed response parsing and fail-closed `HarnessDebtError`.

This step does not edit migrations 17, 18 or 19, the G5 executor, HC/HA/HM/HL,
or any frozen manifest, and it is not production activation.

```bash
uv run --frozen python -m v29.migrations accept --profile g5h
uv run --frozen python v29/tests/test_cleanup_debt.py
uv run --frozen python v29/tests/test_cleanup_debt_registry.py
uv run --frozen python v29/tests/test_harness_debt_unit.py
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_executor_registry.py
uv run --frozen python v29/tests/test_g2_successor_ready.py
uv run --frozen python v29/tests/test_stream_registry.py
uv run --frozen python v29/tests/test_harness_registry.py
uv run --frozen python v29/tests/test_harness_attempt.py
uv run --frozen python v29/tests/test_episode_registry.py
uv run --frozen python v29/tests/test_episode_snapshot.py
```

`accept --profile g5h` applies `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21`
on a scratch PostgreSQL 18.4 cluster, proves replay, verifies the executor,
stream, Harness, episode and cleanup debt contracts, proves unknown probe 22
rejection, and records cleanup.

## G5H durable event bindings and H2b live listener (WP2 registration)

G5H WP2 registers version 21 (`0021_cordis_harness_event_bindings`) and extends
the `g5h` registry profile to `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21`.
Version 6 stays deferred, `g5` remains exactly through version 16, `g8s`
remains exactly through version 17, and the current unknown-version probe is
22. Version 21 depends on 7, 13 and 18.

Migration 21 (`v29/cordis/schema_v7_binding.sql`) is additive: it adds the
`harness_event_bindings` table plus the narrow `harness_bind_event(bytea)` and
`harness_read_binding(bigint)` functions. It does not add a second authority,
change the frozen event schema, or grant production activation. The Python
side is `HarnessBindingWriter` / `HarnessBindingReader` in
`v29/runtime/harness_binding.py`.

H2b's listener claim/settle reuses the existing `advance_v2` path and adds no
migration or table. The live listener gate is
`test_harness_listener_live.py` (28 live cases: five modes plus error/unknown);
`test_harness_listener.py` (22) and `test_harness_listener_coordinator.py` (26)
cover the unit and coordinator paths.

```
uv run --frozen python -m v29.migrations accept --profile g5h   # applied 1..5,7..21; probe 22
uv run --frozen python v29/tests/test_harness_binding.py        # 17 live
uv run --frozen python v29/tests/test_harness_binding_unit.py   # 16
uv run --frozen python v29/tests/test_harness_listener_live.py  # 28 live
```

`accept --profile g5h` applies `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21`
on a scratch PostgreSQL 18.4 cluster, proves replay, verifies the executor,
stream, Harness, episode, cleanup debt and event-binding contracts, proves
unknown probe 22 rejection, and records cleanup.

D-G5H-19 (durable event binding) and D-G5H-22 (H2b live) are closed by this
evidence; D-G5H-06 (§13.4 path authorization) and D-G5H-14 (claim-first, no
exact replay after claim loss) stay open/documented.

## G5H-R1 durable S1 tool dispatch idempotency (R1)

G5H-R1 is a separate milestone after the G5H closeout; it is **not** production
activation and does not change the H1-H4 stage exit table (still `PENDING`).

The S1 `tool_call` dispatch path now has a durable, pre-execution attempt
admission:

* `v29/runtime/harness_attempts.py` implements T1. It reuses migration 18's
  `harness_event_append(harness.prepared)` and `harness_attempt_fold`, adds no
  table or migration, and closes the decision set to
  `fresh / replay / pending / unknown / conflict / stale / refused /
  integrity_error`. Only the single committed writer of the prepared slot is
  `fresh`; every other decision returns before G5. A caller-supplied
  `harness_attempt_id` must equal the Host-derived
  `uuid5("v29-harness-attempt:{effect_id}:{attempt}:{fence}")`.
* `v29/runtime/harness_dispatch.py` implements T2 as one writer connection, one
  transaction, one commit: `harness.dispatched` -> real
  `pgagent_wasm.execute_step` (exactly once) -> optional episode CAS ->
  `advance_v2` settlement -> terminal `harness.settled/unknown` -> stream
  projection. No port, observer, second connection or automatic retry is used.
  Any failure rolls back with no receipt, settlement, terminal event or stream
  entry; `commit` uncertainty is reported as `commit_unknown` and never
  replayed.
* `HarnessGateway.send` now fails closed without `admission`/`execution`
  (returns `send_uncertain` + `settlement="withheld"` with zero invoker calls).
  The legacy slot hooks are deprecated test hooks and never authorize
  execution. `ExecutionResult` gained trailing `settlement` / `replayed`
  fields, and `worker.settlement_envelope` refuses to settle a `withheld`
  result. The worker/driver are not wired to the harness path.
* Replay reads only the already committed `v29_cordis.effects.outcome`, binds
  it with the terminal `output_digest` and `receipt_digest =
  effects.outcome_digest`, and returns `replay_unavailable` (withheld) when the
  binding cannot be proven. No response is synthesized.

Deployment prerequisite (A5-P, not a migration): the single-connection T2 needs
`GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime`.
The code does not apply that grant; without it T2 fails closed (`42501` ->
`execute_denied`, withheld) rather than opening a second connection. Run-scoped
attempts also require a `run_stream_state` row (F4: no production writer yet;
the live gates use fixtures).

```
uv run --frozen python -m v29.migrations accept --profile g5h   # exit 0; applied 1..5,7..21; probe 22
uv run --frozen python v29/tests/test_harness_protocol.py        # 759
uv run --frozen python v29/tests/test_harness_gateway.py         # 1089
uv run --frozen python v29/tests/test_harness_composition.py     # 620
uv run --frozen python v29/tests/test_harness_idempotency.py     # 433
uv run --frozen python v29/tests/test_harness_negative.py        # 185; not_implemented=0
uv run --frozen python v29/tests/test_harness_attempts.py        # 306
uv run --frozen python v29/tests/test_harness_attempts_live.py   # 127 live; receipts=0
uv run --frozen python v29/tests/test_harness_dispatch.py        # 209
uv run --frozen python v29/tests/test_harness_dispatch_repro.py --expect=fixed  # 43; A1-A9 PASS
uv run --frozen python v29/tests/test_harness_dispatch_fixtures.py  # 246 (manifest/digest/build/hygiene)
uv run --frozen python v29/tests/test_harness_dispatch_live.py   # exit 0: 18 PASS / 0 FAIL / 0 BLOCKED
```

The live matrix `R1-01 .. R1-18` passes on a real scratch PostgreSQL 18.4 with
real `execute_step`; each admitted attempt performs exactly one
`execute_step`, cross-checked against `pgagent_wasm.step_receipts`. `R1-18`
covers eight committed lanes: the C17 normal/failure matrix
(`invalid_response`/`trap`/`denied`/`timeout`/`unknown`) plus Rust and MoonBit
normal lanes. The three normal lanes are a real `succeeded` S1 business
dispatch with the same canonical output digest; `denied`/`trap`/`invalid_response`
are distinct real authority branches; `timeout` is the real
`statement_timeout` cancel (SQLSTATE `57014`, no receipt, no terminal, T2
rollback, retry `pending`); `unknown` is the real S1 uncertainty channel
(`harness.unknown`). A duplicate request never performs a second execution.

**Controlled fixture build (R1-18).** Lane assets are committed text sources
under `v29/tests/fixtures/harness_dispatch/` (README, `manifest.json`,
`build.py`, six C sources, Rust crate, MoonBit `impl.mbt`). No `wasm`/`cwasm`/
`dylib`/`target`/cargo cache is committed. Every live run rebuilds the lanes
through the controlled entry, writes artifacts only to the ignored
`v29/.scratch/r1-fix-02/<run-id>/` tree, and verifies the locked
`source_digest`/`component_digest` from `manifest.json`
(`digest_match=True` per lane). The fixture gate also refuses unknown lanes,
unsafe run ids, path traversal, evidence roots inside the fixture tree, digest
tampering and toolchain drift. Local prerequisites: clang 23.1.6,
wasm-tools 1.263.0, a Rust nightly with `wasm32-unknown-unknown`, and
MoonBit `0.1.20261218` (or the pinned `toolchain.lock`); missing toolchains are
BLOCKED, never faked. The live gate also needs the pinned G5 *host extension
library*: `budget.ensure_library()` cannot rebuild it with the current offline
cargo cache, so the gate falls back to a local staging copy
(`v29/.scratch/h2a-harness-guests/c17/bin/libpgagent_wasm.dylib`,
`sha256=808fb002…`); this is environment provisioning, not a lane component,
and a clean machine without it reports BLOCKED.

**Offline Cargo.** `test_harness_process_v25_live.py` builds
`v29/exec/native` with `--offline --locked`. The machine must have the ten
locked registry crates in the Cargo cache (run `cargo fetch --locked` once with
network access, or pre-seed crates whose checksums match `Cargo.lock`). No
manifest/lockfile change and no `--offline` removal is needed; after the cache
is seeded the gate runs fully offline and loads
`v29/exec/native/target/release/libv29_exec_native.dylib`.

Non-goals: observe execution, inverse/teardown authority, H4
timeout/crash/unknown lanes, HC section 14 G8-S, retention, production
activation, new migrations, edits to frozen SQL, and `RuntimeWorker`/driver
wiring.

Evidence and status: `docs/reviews/v29-g5h-r1-00-transaction-audit.md`,
`docs/reviews/v29-g5h-r1-review.md` (§8–§9), `docs/reviews/v29-g5h-r1-closeout.md`
(§9), and the `R1` sections of the conformance matrix and deviation ledger. The
R1 milestone commit is `v29: enforce durable S1 dispatch idempotency`; the
mandated stage regression is green (`test_harness_lifecycle.py` 138 live and
`test_harness_process_v25_live.py` exit 0 after R1-FIX-01/03), and R1-18 is
PASS after R1-FIX-02. Residuals (host-library provisioning,
`run_stream_state` has no production writer, A5-P grant, global advisory lock
throughput, no worker wiring) are listed in the closeout.

## G6 multi-language Harness envelope (G6-1..G6-3 PASS + R2 requalified; G6-4 PASS — G6-S1 PASS under B; original A unmet; D-G6-01 RESOLVED by user B choice)

G6 builds the envelope-v1 (`pgagent:fiber-core@1.0.0`) guest trees behind the
G5H Harness dispatch path. Current coordinates are Wasmtime **52.0.1**,
parser-v2 `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`
(migration 25 `0025_wasm_parser_v2`), and `g5h` = `1–5,7–25` (version 6
deferred) with unknown probe **26**. Earlier `g5h` passages in this README
(`1..5,7..21`, probe 22) are historical.

| Stage | Status | Commit |
|---|---|---|
| G6-1 entry gate | **PASS** (entry closure) + **R2 requalified** (`G6-1-R2`) | `3b4b0783` |
| G6-2 stage gate | **PASS** + **R2 requalified** (`G6-2-R2`) | `30b3c0ed` |
| G6-3 stage gate | **PASS** + **R2 requalified** (`G6-3-R2`) | `ba2ec452` |
| G6-4 live matrix / closeout | **PASS** (revision-2 / G6-S1) — 17/17 conjuncts | `04e1d6b9` |
| G6-S1 (overall) | **PASS under recorded B scope** (C17 + Rust + MoonBit); original A (C17 + Rust + JS/TS) unmet; D-G6-01 RESOLVED by user B choice | — |

Revision 2 is the user-directed repair of the rejected G6-4 candidate: G6-1 was
reopened, deep plan §7.2's requirement for formal-tree `unknown` and
formal-tree-own trap/denied ABI was preserved, and the requirement was
implemented as formal probes instead of being waived. Contract §4.6.1 defines
the test-semantics probe operations, deep plan §11 defines ownership, the
`G6GuestDispositionMatrix_PASS` predicate and the R2 requalification formulas,
and `v29/wasm/vectors/probes.json` defines the three deterministic probe
vectors (`PROBE-GUEST-UNKNOWN-01`/`g6.unknown`, `PROBE-GUEST-TRAP-01`/`g6.trap`,
`PROBE-GUEST-DENIED-01`/`g6.denied`). The three formal trees implement them and
G6-4 records the live results. The 17 G6-4 conjuncts are **17 PASS**:
`G6DocsComplete` and `IndependentReview_ACCEPT` became PASS with the fresh
revision-2 review, and `G6LiveMatrix_PASS` / `G6GuestDispositionMatrix_PASS`
are satisfied by the formal probe ops.

The revision-2 independent review
[v29-g6-final-review-r2.md](../docs/reviews/v29-g6-final-review-r2.md)
(sha256
`938a298bf1f7b60c47ae4e43a4b8490e32bcbee10bae4d53cf8fa7d333358723`)
**ACCEPTs** the revision-2 candidate for G6-4 and, under the recorded B scope,
for G6-S1. The revision-1 review `docs/reviews/v29-g6-final-review.md` (sha256
`0351033c7f203c454e1e0948a32d187000ff7736e571f5793440e577b8d2a0a7`) remains
**REJECT** as historical revision-1 evidence; the revision-1 14/17, `BLOCKED`
and the pre-ACCEPT `CANDIDATE-R2` / 15-of-17 readings are historical too and no
longer describe the current status. G6-4 is
**PASS（revision-2 / G6-S1，2026-12-28）**. Scope is B = C17 + Rust + MoonBit;
the original A minimum set
(C17 + Rust + JS/TS) is **not met**. The JS/TS S1 verdict is **NO-GO**
(S3/deferred INCONCLUSIVE); no JS tree, no C/C++ substitution and no Wasmtime
52 JS result exists. **D-G6-01 is RESOLVED by the user’s explicit B-scope choice**
(2026-12-28; [scope decision](../docs/reviews/v29-g6-scope-decision-2026-12-28.md)), with
original A still unmet; D-G6-07 and D-G6-09 remain RESOLVED (ledger: 9 RESOLVED / 0 OPEN).

Trees and evidence (revision 2 current):

- C17 declared 12,498 B (`2e519f29…`; core 11,971 B), Rust declared 10,057 B
  (`2e476d43…`; core 9,503 B), MoonBit declared 26,532 B (`9315856a…`; core
  25,967 B); all have 0 imports, one outer `step` export, the frozen `fiber`
  target, and are ≤65,536 B. Two-round builds are byte-identical. The MoonBit
  H5c original 13 files are byte-unchanged and the H5b C1/C2 markers are
  retained; the envelope and probe guest live in the isolated `harness/**`
  tree. Revision-1 declared values (11,453 / 9,131 / 25,776 B) are historical.
- `uv run --frozen python v29/tests/test_multilang.py` → 50 cases / 2108
  checks, `two_round=identical`; each tree has golden 9 / guest-negative 4 /
  probes 3, and the static gate probes each tree with the PATH-resolved
  wasmtime CLI (51.0.0 at authoring; offline probe only; G5 live engine is
  52.0.1) for the unknown response bytes, wasm trap and ABI `err`
  `guest step denied`. `golden.json` (`1346d86b…`) and `abi-negative.json`
  (`f49a971b…`) are unchanged from revision 1; `probes.json` is `95a6fbc4…`,
  `manifest.json` is `6f0b6c29…` and `build.py` is `e3746ddd…`.
- `uv run --frozen python v29/tests/test_multilang_live.py` → 3 languages /
  456 checks on a real disposable PostgreSQL 18.4 with G5, `g5h`,
  `RuntimeWorker(harness_opt_in=True)` and T1/T2. Normal N=42 response
  `8633c226…` (78 B) / output `84ec1b15…`, failure 2^53 `b67bf277…`, refused
  unsupported op `e431e7d7…`, unknown probe `64408145…` (103 B); all three
  languages are identical. `g6.trap` produces a canonical ABI trap and
  `g6.denied` a canonical ABI `err` (`guest step denied`), both without a
  response document, with host `responded_error` + `guest_trap`/`guest_denied`,
  effect `failed` and terminal `harness.settled`. Every probe attempt has
  exactly one `execute_step`, one receipt and one T2 commit; duplicate/replay
  adds no execution; `harness_opt_in=False` writes zero Harness events. The
  evidence run is `v29/.scratch/g6-live/run-20261228T100249Z-57806` (private
  scratch, not committed).
- R2/G5 regression is green: 47 commands exit 0 (28 R2 core/stage harness
  tests + 8 R2 runtime + 11 G5; the older "core 16 + stage 13" grouping
  includes the separately run `accept --profile g5h` command and is not this
  sweep), including `test_harness_dispatch_live.py` 18/18,
  `test_harness_dispatch_fixtures.py` 246 and `test_harness_lifecycle.py` 138
  live; the 11 smoke variants are also exit 0. `g5h` accept passed twice with
  the exact applied set, `probe=26 cleanup=pass` at
  `2026-12-28T10:05:33Z` / `10:05:44Z`. `test_contracts.py` exits 0
  (`static_preflight=pass`, `migration_accept=pass_green exit_code=0
  vectors_pass=5`); the single-loader check allows only the test-only
  `v29/tests/_crash_child.py` alongside `v29/migrations.py`.
- No frozen SQL/control/manifest change, no new migration, no production
  activation. The revision-2 G6-4 implementation, evidence, three G6 closeout
  docs, and both review files were committed and pushed as `04e1d6b9`
  (`v29: close G6 with formal disposition probes and G6-S1`). The scope-decision
  record and this current-status correction are a follow-up documentation
  commit; no G6 code changed in that follow-up.

Evidence boundaries: the three probe ops are **test-semantics only** and are
not production handler operations; probe requests still satisfy the full
envelope validation and G5 ceilings. `unknown`, `trap` and `denied` are now
formal-tree live cases, closing the revision-1 blocking gap; `timeout` and
`crash` remain R2 fixture-lane/smoke regression only and are not part of the
deep plan §11.1 required inventory. The fixture lane still does not substitute
for formal-tree live evidence. Probe-level duplicate/replay is `defined_not_live`
in `probes.json`: the live gate does not replay a probe attempt, and that
behaviour is delegated to the shared settlement/replay path (baseline replay and
the R2 regression are live). For `g6.trap`/`g6.denied` the "no response document"
boundary is the formal ABI `trap`/`err` plus the G5 public outcome
`trap`/`denied`; the live gate does not separately assert the absence of an
`output_b64` field. This README does not claim the original A minimum, an
unlabelled overall G6 PASS, all-repository test green, or any Wasmtime 52 JS/TS
execution result.

Evidence paths: [G6 deep plan](../docs/plans/v29-g6-deep-plan-2026-12-28.md)
(§11 revision 2), [guest contract](../docs/designs/v29-g6-guest-contract-2026-12-28.md)
(§4.6.1 probe ops), [conformance matrix](../docs/reviews/v29-g6-conformance-matrix.md),
[deviation ledger](../docs/reviews/v29-g6-deviation-ledger.md),
[JS/TS verdict](../docs/reviews/v29-g6-js-ts-verdict.md), the
[revision-2 independent final review](../docs/reviews/v29-g6-final-review-r2.md)
(sha256 `938a298b…`, verdict ACCEPT), and the
[revision-1 independent final review](../docs/reviews/v29-g6-final-review.md)
(sha256 `0351033c…`, verdict REJECT, historical).

## Pre-G7 cleanup and synchronous Host Import entry (A1–A6)

This section records the current, bounded pre-G7 state without rewriting the historical gate
receipts above. Older G2 `9/2/4/7` results and older `g5h` probe 22 passages remain historical.

- **G2 M9 successor binding (R+C).** `docs/reviews/v29-g2-core-scope-v3.json` adds exactly
  the two successor bindings while preserving the 22-row matrix and seven non-claims. The
  final-r6 main-candidate run is `06ffd7b4-66d0-4e2a-b19b-0fe12451133e`: base
  `11cafccf-954e-43d9-b77b-939c07dc0a08`, base partition `2/2/11/7`, assessed
  **`11/0/4/7`**, Core `closed`, Integrated **`incomplete`**. Result schema is
  `v29-g2-cross-coverage-v3`, scope manifest digest
  `2eb68dea53440ca3ef8402c911dd0f6c9083d88011d4f2850ea4af39258d62e4`, source-bindings
  manifest `a27106a7f8265a5b269c08347e00afc4bd212bc76d00292e5a4896522a721637`,
  binding-set digest `b40e34aa189da09c8483807002228e13f9b72f1bcb9f330e9ab5b18abede22d9`,
  result document digest `c7fbc80e640ae328bab58f60600a4129f1dadc3f790a7965b302bc92c882562c`,
  raw result SHA-256 `6e65edd9271e4c772548adb9763a522d9e704e866c20c26cf08c8875dd0443a7`.
  READY binds the `g4r` 32-lane gate; CREATION binds the `g4r` seven-lane gate.
  The four deferred parks remain `not_run`; `15/0/0/7` is not claimed. R-only run
  `ab8381bc-36b2-4b7a-886b-4e909fd19bd6` is **`10/1/4/7`**, with result document
  digest `d1ff8bd7312537991de3525b84bd8a56534f41c2396e63d226c3b6e2d33d0a73` and raw
  SHA-256 `52a24e8ec9ec32f34e8f8a471d82676f59b549c5438b4578c0b22fcf9148cb08`.
  The final-r4 run remains predecessor history, not the current binding.
- **G5 Wasmtime 52 / parser-v2 requalification.** The current coordinates are Wasmtime
  `52.0.1`, `wasmparser-0.264.0` / `wit-parser-0.264.0` / `wasm-tools-1.264.0`,
  migration 25 `0025_wasm_parser_v2`, `g5h=1–5,7–25`, reserved hole 6 and unknown probe
  **26**. A3 is **REQUALIFIED (49/49, scoped)**: all six executor gates have two clean
  rounds; `test_g5_executor_registry.py` is 154 live cases and
  `test_g5_g3_g4_integration.py` is 254 live cases. The full protective regression is
  `26 gates / 1318 cases`, aggregate `19/19`, with frozen G1/G2 evidence intact.
  Offline directory-source vendoring (188 locked packages), an external `TMPDIR` and a
  narrowly scoped `.DS_Store` cleanup retry were environment inputs, not production
  changes or widened acceptance. See `docs/reviews/v29-a3-g5-52-requal-delivery-2026-12-28.md`.
- **G5H and historical ledgers.** A4 leaves all **56/56 HM exit rows PENDING**; the R1
  final `18/18` and R2 results retain only their scoped acceptance, not current H1–H4
  closure. A5 reconciles 33 records across G0/G1/G1-R/G3/G3s/G4. G1-R DEV-06 is narrowed
  to real M2 adapters (`SqlCommandPort`, `SqlQueryPort`, `SqlSessionPort`,
  `SqlCordisDriverPort`): execute/query/send are scoped pass, prepare/finish partial;
  general query/RLS, production V25 finish, descriptor-bearing claim and universal
  `LedgerPort` remain open. G0 frozen bytes and G3 closeout denominators are preserved.
- **G6 scope.** The accepted B scope is C17 + Rust + MoonBit; original A (C17 + Rust +
  JS/TS) remains unmet and no Wasmtime 52 JS/TS result is claimed.
- **G7-0 design and transaction boundary.** The executable plan is
  `docs/plans/v29-g7-sync-host-import-deep-plan-2026-12-28.md`. Main design §13.4 now allows
  targeted changes to the same `pgagent_wasm` crate and real Harness composition, not a
  second executor/loader/authority. `fiber-core@1.0.0` keeps its original zero-import,
  depth=1, runtime manifest and budget semantics. `fiber-host@1.1.0` uses its own
  `contracts/**/expected.wit`, admission/runtime identity and is **disabled by default**.
  G7 query uses `REPEATABLE READ`; M8-R new debt writes and first ready use
  `READ COMMITTED`. The synchronous path forbids mixing them through capability closure,
  IDLE+RR checks and RC/writer negative cases. Synchronous invoke is wasm-body only;
  external targets return `external_target_requires_commit`, with post-commit continuation
  reserved for the separate G7-X plan. Reentry and the required independent Reviews are
  prerequisites for any enablement, not for reading the plan.

A1's pre-integration evidence does not substitute for the final main-candidate rebind. Any
change to `v29/README.md`, selector dependencies or the binding runner requires a fresh UUID,
source re-enumeration and formal R+C/R-only rerun before matrix/ledger closeout. Production
activation, full G2 integrated, full G7, G7-X and H1–H4 exit remain separate acceptance tracks.

## G8-F fault, concurrency, security and restore freeze (2026-12-31)

G8-F 只做验证与冻结，不新增运行能力：不新增 migration、不改 probe（仍 `max=33`/`probe=34`）、
不改 14/17/18/19/20/21/22/23/25/26/27/28/29/30/31 的冻结字节、不新增第二 stream/event/receipt/
cursor/scheduler 权威。

- **F0**：只读事实确认并回写计划 §1.6（S-1…S-7 全 delivered；Q1=step 32 `pg_notify` trigger、
  Q3=无 terminal 旁路、Q4=cold-copy 可得/PITR 不可得、Q6 噪声 10.1%；18 个复用 gate 在当前 HEAD 全绿）。
- **F1a** `v29/tests/test_crash_matrix.py`（80 cases）：三条 lane 与 stream 提交点的真实
  进程崩溃（`os._exit(17)` 在编号 commit）——claim 后崩溃零外呼、unknown facts 提交后崩溃只投影一次、
  append 未提交无半 entry、append 已提交同请求 replay；并发 start/claim/projection、ACK 丢失重读、
  迟到第二份事实不二次结算。
- **F1b** `v29/tests/test_observer_isolation.py`（141 cases）：`v29_readonly` 只读登录对 5 张
  `DRIVER_TABLES` 仅 SELECT、18 项写权限全 false、所有 DML/advance 42501、重连零增量、快照差分恒空；
  精确类型 seam（dispose/lifecycle）拒绝 duck-typed 替身的事实被显式记录。
- **F2a** `v29/tests/test_security_matrix.py`（62 cases，4 条 `not_run` 子项不计 cases）：信任根 11 场景重跑、实测 mode 语义
  （owner + 无 group/world 写）、凭据/推理/续传 token 公开面清零、子进程 env allowlist、
  agent-loop `max_steps` 与 wasm step 预算分离、截断 CAS fail-closed。`F2-SEC-002`（使用点替换窗口）
  为 `NOT_RUN: use_point_not_observable`，不计 PASS。
- **F2b** `v29/tests/test_restore.py`（159 cases，RR-002/RR-004 为 scoped）：cold-copy restore drill 下 RR-001…007 与两个正例；
  恢复前 `dispatch_open=false`、五项对账全过才 reopen、缺字节只 quarantine + debt、零重发；
  PITR/生产恢复点 `not_run: pitr_unavailable`。
- **F3**：`docs/reviews/v29-{conformance-matrix,deviation-ledger,final-review}.md`、
  `docs/tutorials/v29-plugin-authoring.md`、`docs/runbooks/v29-operations.md` 与本 README；
  两轮 clean 记录在 matrix §4 与 `prompt-exports/g8f-round{1,2}.json`（0600，gitignored）。

**当前判定（2026-12-31）**：`CC-G8F-002-01` 之后 **F3 = PASS、G8-F reference freeze（候选 `33c58e1d`）**。37/37 required gate 两轮全绿；`B-G8F-002` 由单文件 F2+F1 修正闭合（50 次独立验证 50/50、settle guard 触达/拒绝 50/50、目标零成功结算）。历史候选 `997fb071` 的 `not_qualified` 保留不改判。`NOT_RUN` 行（`F2-SEC-002`、`F2-SEC-003N`、`F2-RES-005T/R`、RR-002/RR-004 scoped 半边、PITR）仍不计 PASS。详见 `docs/reviews/v29-final-review.md` 与 `v29-deviation-ledger.md`。

**非目标（仍不成立）**：G8-F 不等于 G9、G10 正式 Gate 或生产启用；不声明通用 durable execution、
自动接管、跨版本恢复、外部 exactly-once、真实删除、签名/隔离或生产 PITR；真实 provider 不在 G8-F
gate 内重跑（A3 已在 `9aaa0acb` 单独 PASS）。逐条 residual 见 `docs/reviews/v29-deviation-ledger.md`。

## G9 异步准入与默认关闭执行器 successor（G9-1 / G9-2 / G9-2.S）

[技术补证](../docs/reviews/v29-g9-0-followup-qualification-2027-01-01.md) 已在独立 PostgreSQL 18.4 和宿主探针上完成。产品资格另见[一致性矩阵](../docs/reviews/v29-g9-conformance-matrix.md)与[偏差台账](../docs/reviews/v29-g9-deviation-ledger.md)。产品开工前冻结的 G9-S1 范围为 C17、Rust、MoonBit 全向 L1+L2；L3 受上游 B3/B5/C2 阻断。

**G9-2 里程碑状态（2027-01-03）**：默认关闭执行器（step 35）与 profile-v2 子调用 successor（step 36）的正式无参入口 `v29/tests/test_g9_async_live.py` 已实现并在两个全新绝对路径干净副本（r1/r2）实跑：每轮 12/12 命令成功（其中 `--preflight` 与 B06/SQL 目录/B1-B2/向量/13 项矩阵 5 个外部探针只记 `PRECHECK_ONLY`，不计正式 PASS；正式门禁为 56 项 A01–A10/B06 观测）；静态 315、注册 169、`accept --profile g9`、31 项预检、B06/SQL 目录/B1-B2/向量/13 项矩阵、Rust 参考协议双轮和隔离 R05 27/27 均通过；两轮 dylib SHA-256 均为 `dcb5706ccf98c2d1187407051ae5a3e7290e928e3d58251797e57df4b2bf9c5b`。证据见矩阵与 `prompt-exports/g9/5896e7b763f7f93f61a48b86b6195b4247d59470/r1/clean-round-42d10ec161/round-summary.json`、`.../r2/clean-round-f21dd9a070/round-summary.json`。这 **仅** 闭合 G9-2，不声称 G9-S1、三语言全向 B01–B05、L1+L2 或生产启用；原 38 向量/10 谓词分母不变。

**迁移链与扩展版本**：`g9` 组装 G7 的 1–5、7–28 后依次追加 `34`（`0034_wasm_async_admission` 准入）、`35`（`0035_wasm_async_executor` 执行器）和 `36`（`0036_wasm_async_child` 子调用 successor，`depends_on=(35,)`），保留洞 `6`，未知探针号统一为 **`37`**；不把 29–33 加入该链。`pgagent_wasm.control` 的 `default_version` 仍为 **`1.1.0`**；扩展 `1.2.0` 安装/升级脚本（`pgagent_wasm--1.2.0.sql`、`pgagent_wasm--1.1.0--1.2.0.sql`）通过隔离 staging 与显式 `VERSION '1.2.0'` 使用，新增 4 个 `$libdir/pgagent_async` 私有成员（`_execute_async_step_native`、`_read_async_exec_diag`、`_execute_async_child_step_native`、`_execute_async_vector_probe_native`；扩展共 7 成员），owner 均为 `v29_wasm_extension_owner`、撤销 PUBLIC、只向指定执行角色授 EXECUTE（向量探针另限 `v29_g9_qual_diag` 主体、显式事务与 SQL/C 双层校验），旧成员、符号与 ACL 不变。所有迁移仅在本地一次性资格集群使用，禁止生产启用。

**v1 准入与 v1 执行不变**：准入 profile `v29-wasm-async-admission-profile-v1`、WIT（sha256 `2d19b45e…4246`）、`artifact_admissions` 约束、`async_admission_gate` 语义和 step 34 SQL 全部冻结未改。v1 入口 `pgagent_wasm.execute_async_step(uuid,bytea)` 保持原行为，即便存在打开的子 pin/edge 也不会发起子调用（op=1 仍为宿主回显）。

**v2 子调用 successor（step 36）**：独立执行 profile `v29-wasm-async-admission-profile-v2`（`profile_digest` `9086a3da9024c8b1a4739c447204555763ba2d4871578b8bc4fd326b4938a1e9`，op registry digest `7d18042664abc074742b59125723ac0b3f143aca092199ac688b6d9e12679d18`；op `1` 为 `child.step` 调目标子组件 `step`，op `4` 为 `host.yield` 协作让出）。child 最大深度 2（`ChildLeaf` 内拒绝再发起 op=1 孙调用）、每根最多 4 次子调用、子帧燃料片上限 20,000,000；只有子 `Ok`（信封 tag=0）才退还未用片燃料，子 typed error（tag=1）和 trap/超时（tag=2）均不返还。父子使用同一后端根 C 调度器下的独立 Wasmtime Store/Instance，只从密封 AOT 表加载（缺镜像报 `aot_missing`，无 JIT 回退）。

**授权 pin/edge 与边界重验**：4 张 append-only 表（`async_child_profile_pins`、`async_child_pin_events`、`async_child_edges`、`async_child_edge_events`）由 `v29_wasm_extension_owner` 持有，PUBLIC 无权限，触发器拒绝 UPDATE/DELETE/TRUNCATE（被外键引用的表 TRUNCATE 亦由 PG 以 `0A000` 拒绝）。pin/edge 由 `v29_loader_admin` 通过 6 个管理函数 bind/open/close，**默认无 open 事件即关闭**。子调用入口为 `pgagent_wasm.execute_async_child_step(parent_admission uuid, request bytea) RETURNS bytea`（`row_security=on`，owner `v29_cordis_executor`，EXECUTE 仅授 `v29_wasm_executor`）。C 边界只在与 Rust 隔离的 `PG_TRY` 中执行 PG/SPI 操作：入场、每次外层边界、子返回恢复前和发布前均在新快照重验父 `async_admission_gate`、父 pin 与相关 edge/子 pin；门闩全部默认关闭。SQLSTATE 首错保留（含 `22012`、`57014`、`55000`），清理二次错误触发单 backend `FATAL` 隔离而不影响 postmaster。

**离线运行入口与诚实状态**：运行前须准备 E3 离线构建/vendor 与密封 AOT 输入、各语言测试件和原 G7 隔离安装包（均不随 Git 发布）。所有 cargo 命令使用 `+1.99.1`、`--offline --locked` 并设 `CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0`。无参正式门禁需 `G9_ASYNC_EXECUTOR_LIBRARY` 指向同源 sealed-AOT 构建的 `libpgagent_async_native.dylib`，并以 `G9_ROUND=r1|r2` 标识轮次；clean 构建须固定 `@rpath/libpgagent_async_native.dylib` install name 与路径 remap，跨轮比较 dylib 字节。向量期望由 `v29/wasm/languages/rust/async/build.sh` 双轮离线生成并核对 `v29/wasm/vectors/g9-async.json`（SHA-256 见矩阵）。

```bash
umask 077
export UV_OFFLINE=1 CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0
export PGRX_PG_CONFIG_PATH=/absolute/path/to/locked/pg_config
export G9_ASYNC_EXECUTOR_LIBRARY=/absolute/path/to/clean/libpgagent_async_native.dylib
python_bin="uv run --frozen python"  # 隔离离线环境可等价使用已安装依赖的虚拟环境 python -B
$python_bin v29/wasm/pgagent_wasm/async_resolver/build.py \
  --vendor-dir "$G9_E3_VENDOR" \
  --builds 1 --verify-manifest v29/wasm/pgagent_wasm/async_expected_contract_manifest.json --json
$python_bin v29/tests/test_g9_async_static.py          # admission-only lane（1..34），315 cases
$python_bin v29/tests/test_g9_registry.py              # 169 cases
$python_bin -m v29.migrations accept --profile g9     # applied ...34,35,36 probe=37 cleanup=pass
$python_bin v29/tests/test_g9_async_live.py --preflight  # 31 cases PRECHECK_ONLY，非正式 PASS
$python_bin v29/tests/test_g9_async_live.py             # 正式 A01–A10/B06（G9_ROUND=r1|r2），退出 0=PASS
OUT_DIR="$G9_ROUND_EVIDENCE/rust_reference" bash v29/wasm/languages/rust/async/build.sh  # 两轮二进制/向量一致
```

**非目标与未闭合缺口**：G9-S1 其余原向量/谓词（B01–B05 三语言互调、D01–D05、C01–C08、P6 范围外项等）仍为 `NOT_RUN` / `NOT_RUN (scope-excluded)`；本次不发布三语言 parity 或 G9-S1 PASS。E3 pinned Rust A/B guest 是真实执行对象，但精确重建所用的 `rustc 1.102.0-nightly (c82ce1563 2026-11-27)` 在本机工具链不可用；本机 `1.100.0` 可编译源码却产生不同字节，因此 `L/rust/async` 交付为协议/正式向量预言机并校验 pinned sealed AOT，不宣称 Rust guest 已重编或 G9-S1 闭合。A03 重复 completion/ticket、A06 每根 4 次成功/第 5 次 child push 拒绝与 ChildLeaf 孙调用拒绝仍在 native/Rust unit 边界覆盖并登记于台账，未冒充 PG 单向量；`async_continuation.rs` 仅提供有界版本化业务材料构造函数，外部目标在 wave 5 前一律返回 `external_target_requires_commit`。旧干净轮证据（因绝对 `LC_ID_DYLIB` 路径被 supersede）原样保留、不计 PASS；G2/G7/G8-F 历史结论不随本节重新授予。
