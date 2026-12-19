---
id: v29-g2-b7-receipt-coverage-implementation-plan
type: implementation-plan
status: proposed
date: 2026-12-19
gate: G2
slice: B7
closes: D-G2-02
---

# V29 G2 slice B7 — receipt/coverage schema implementation plan

## 0. Status, scope, and measured baseline

This is the implementation handoff for B7. It is not evidence that B7 has run. The design document is deliberately uncommitted; implementation agents must also leave all changes uncommitted for the orchestrator.

The measured starting state is supplied by the B7 brief and is not re-derived here:

- Step `0007_cordis_kernel` contains 174 step functions plus the declared `debt_resolve` G1-stub replacement. `v29/cordis/schema_v2.sql` and `v29/cordis/guarded_ddl_manifest.json` are generated outputs and are read-only in this slice.
- The accepted gates are kernel 96, install 188, pin 82, inverse 405, events 1162, debt 136, concurrency 493, and operator 23 cases: **2,585 cases total**.
- `accept --profile g2` applies `1,2,3,4,5,7`, leaves version 6 unmarked, proves cleanup, and emits no receipt.
- G1 remains `migration_accept=pass_green`, `vectors_pass=5`, and `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`.
- D-G2-02 is the A-severity deviation closed by this slice. Closing it does **not** assert that the whole G2 gate is closed.

B7 delivers only the G2 evidence contract, its validators and negative matrix, integration into the existing acceptance orchestrator, and the associated public documentation. It does not port more Cordis behavior, alter SQL, change ACLs, or add a loader/writer.

### Existing mechanisms to reuse, not recreate

| mechanism | existing location | B7 use |
|---|---|---|
| Canonical JSON | `v29/contracts/envelope.py::canonical_json_bytes` | All document and inventory digests |
| Sole public apply entry | `v29/migrations.py::accept` / `_accept_g2_registry` | Extend the `g2` branch only |
| Sparse registry and reserved hole | `_load_step_registry`, `_apply_registered_steps`, `_validate_g2_additions` | Supply actual applied-version evidence |
| Guarded manifest admission | `_load_g2_guarded_ddl_manifest`, `_validate_g2_guarded_step` | Bind `step_sha256` and declared inventory |
| Live inventory checks | `_validate_live_catalog`, `_validate_g2_function_inventory` | Run before evidence is constructed |
| ACL observation | `_read_object_acl_observation` | Reuse its `aclexplode(COALESCE(...))` semantics; add function identity arguments for B7 rows |
| Cleanup proof | `ScratchCluster.cleanup_proof`, `_cleanup_proof_ok` | Persist all five fields, explicitly including `socket_removed` |
| Sole private JSON writer | `_write_private_json` | The only function permitted to create either artifact; retains symlink refusal, `O_EXCL`, directory `0700`, and file `0600` |
| Safe public failures | `_failure_evidence`, `_safe_failure_type` | Do not echo raw gate output or exception text |

## 1. Required investigations before editing

These are entry conditions, not extra implementation stages. They require no file writes and must not become open-ended re-measurement of the supplied baseline.

### I-B7-01 — reconcile the matrix revision, without inventing post-B4 history

At planning time, the checked-out `docs/reviews/v29-g2-conformance-matrix.md` ends at §4d, while the brief refers to §4f/§5 and to later accepted gates. The implementer must not guess the missing §4e/§4f prose.

Before B7-S1, the orchestrator must locate the authoritative newer matrix revision or the orchestrator handoff that contains it (start with the file's git history and existing accepted-slice handoffs). If no newer revision exists, use the brief's measured gate facts and the actual accepted gate output to construct the missing public evidence section, while preserving historical sections as historical. Any disagreement between the brief, source, and observed pass line is a park condition, not an invitation to edit a count.

**Handoff to B7-S1:** the final normative §3/§4 row grammar and row IDs to use in synthetic parser fixtures. B7-S2 later materializes that agreed grammar in the real matrix.

### I-B7-02 — establish criterion coverage, not merely gate names

A green gate does not automatically make every similarly named §4 criterion `pass`. For each normative matrix row, record its binding to one or more gates and whether its criterion is `pass`, `partial`, `not_run`, or `not_applicable` from the authoritative matrix evidence. In particular:

- parked debt axes must remain visible and cannot be upgraded by the aggregate case count;
- the scanner/driver and four-port-protocol rows have no dedicated entry among the eight accepted gates and must not be silently marked `pass`;
- §3 non-claims are `not_applicable` evidence boundaries, not executable criteria;
- only the D-G2-02 receipt/coverage row is required to change from `not_run` to `pass` as a direct result of B7.

If the authoritative coverage for a row cannot be established, leave it `not_run` or `partial` as already recorded and name the missing evidence in §5. Do not infer `pass` from a test filename.

### I-B7-03 — verify machine-readable gate identity at integration time

B7-S2 must inspect one fresh output from each literal gate command and confirm exactly one terminal `[passed]` line with `cases=<brief count>` and `vectors_pass=0`. If a count or pass-line shape differs, stop and investigate that gate's source and handoff. Never “fix” the receipt parser by accepting a lower count, an arbitrary integer, a `[not_run]` line, or exit 0 alone.

Known existing edge: `test_cordis_install.py` can print `[not_run]` and return 0. The aggregator therefore classifies **output plus exit code plus expected case count**, not exit code alone.

### I-B7-04 — investigate only if live ACL identity cannot be made unambiguous

Function names alone are insufficient where overloads are possible. B7 should query `pg_get_function_identity_arguments` alongside the ACL row. If the expected grant shape cannot be established from existing code, investigate `tools/compose_schema_v2.py::validate_acl_coverage`, `v29/cordis/schema_v2_adaptations.sql`, and `_read_object_acl_observation`; do not invent a grant count or widen the allowlist. Receipt identity is not a substitute for the still-open full role/direct-write audit (D-G2-16).

## 2. Contract decisions

### 2.1 New schema and domain identifiers

Use new identifiers; do not parameterize or alias any G1 schema or validator.

| purpose | value |
|---|---|
| Receipt schema | `v29-g2-receipt-v1` |
| Coverage schema | `v29-g2-coverage-v1` |
| Receipt domain | `b"v29.g2.receipt.v1"` |
| Coverage domain | `b"v29.g2.coverage.v1"` |
| Cleanup-proof domain | `b"v29.g2.cleanup-proof.v1"` |
| Function-inventory domain | `b"v29.g2.function-inventory.v1"` |
| ACL-inventory domain | `b"v29.g2.acl-inventory.v1"` |
| Matrix-row-set domain | `b"v29.g2.matrix-rows.v1"` |
| Gate-set domain | `b"v29.g2.gate-set.v1"` |

Every domain digest is:

```python
hashlib.sha256(domain + b"\x00" + canonical_json_bytes(document_without_digest)).hexdigest()
```

The validators must reject a correctly recomputed digest under a G1 domain or under the wrong G2 domain. `schema_id`, `v == 1`, `gate == "G2"`, and `profile == "g2"` are exact constants.

### 2.2 Pure evidence module and expected context

Create `v29/g2_evidence.py` as a pure module: no database driver, subprocess, environment access, file reads/writes, or imports from `v29.tests`. It contains:

1. schema/domain constants and the eight immutable gate specifications;
2. the marked-table matrix parser and canonical row-set derivation;
3. document builders receiving all observed data as arguments;
4. `validate_receipt_g2`, `validate_coverage_g2`, and `validate_receipt_coverage_consistency_g2`;
5. forbidden-content and exact-key/type helpers.

Validation takes an explicit expected-evidence context constructed by the caller from the registry, guarded manifest, source files, gate specifications, and parsed matrix. A document is never valid merely because it is internally self-consistent. The production runner lazily imports this module only inside the G2 path, so G1 import shape and module inertness remain unchanged.

### 2.3 Receipt document

The receipt contains exactly the following top-level keys; no optional free-form evidence object is permitted.

| key | required content and validation |
|---|---|
| `schema_id`, `v`, `gate`, `profile` | Exact identity from §2.1 |
| `run_id` | Lowercase UUID text; same as coverage |
| `started_at`, `finished_at` | RFC3339 UTC `Z`, finish not before start |
| `command` | `["uv","run","--frozen","python","-m","v29.migrations","accept","--profile","g2"]` |
| `verdict` | `pass_green` for the persisted B7 green pair; validators also recognize `fail_red` and `not_run` so negative fixtures cannot smuggle either into a pass |
| `postgres` | `server_version_num == 180004`, `major_ok is true`, `connection == "unix_socket_scratch"`, `dsn_recorded is false`; no DSN, host, port, data-directory, or socket string |
| `migrations` | `applied_versions == [1,2,3,4,5,7]`, `reserved_hole_versions == [6]`, `reserved_hole_unmarked is true`, topological order, six ledger rows, replay idempotent, and step name/digest entries derived from the registry |
| `generation` | Literal `uv run --frozen python tools/compose_schema_v2.py --check`, `result == "pass"`, raw `schema_v2.sql` digest, manifest raw-byte digest, `step_sha256`, `function_count == 175`, `declared_function_count == 174`, and `stub_replacements == ["debt_resolve"]` |
| `function_inventory` | Canonical rows for the live `v29_cordis`/`v29_exec` functions: qualified name, identity arguments, owner, security mode, normalized `proconfig`, and SHA-256 of `prosrc`; plus `declared_count`, `stub_replacement_count`, `live_count`, and a domain-separated row digest |
| `acl_inventory` | Canonical effective ACL rows with object type, qualified function name **and identity arguments**, owner, grantor, grantee, privilege, and grantability; plus row count and domain-separated digest. Use effective `acldefault` semantics, not a misleading null-ACL omission |
| `cleanup_proof` | Exact keys `pg_ctl_returncode`, `postmaster_pid_absent`, `root_removed`, `socket_removed`, `destroyed`, `proof_digest`; a green receipt requires `0/true/true/true/true` |
| `gates` | Exactly eight ordered entries from §2.5, each with `name`, literal `command`, `result`, `exit_code`, `case_count`, and `source_sha256`; green requires all `pass`, exit 0, and exact accepted counts |
| `gate_set_digest` | Domain-separated digest over the canonical gate entries |
| `artifact_digests` | Current raw-byte digests for the runner, evidence module, generated SQL/manifest and their declared generation inputs, all eight gate files, and `cordis_b5_fixture.py`; the runner computes that expected map from repository-relative paths and validators compare every entry against it |
| `external_io_count`, `retry_count` | Both exactly zero; as in G1, zero external IO means no external provider/network IO (disposable local processes and scratch sockets are separate); local gate execution is not retried |
| `notes` | Fixed sentence: this is migration/B7 evidence, not complete G2 closure and not vector credit |
| `receipt_digest` | Recomputed under the G2 receipt domain |

Function counts have distinct meanings and must not be collapsed: 174 manifest-declared step functions, one declared replacement of an existing G1 stub, 175 composed step functions, and a live whole-schema count derived as frozen baseline plus 174 additions. The live count is not hard-coded from an outdated matrix paragraph.

### 2.4 Coverage document and the no-cycle rule

Coverage contains:

- the same identity/run fields and `profile=g2`;
- `matrix_path == "docs/reviews/v29-g2-conformance-matrix.md"`, parser version `v29-g2-matrix-rows-v1`, and `matrix_row_set_digest`;
- one result row for every parsed §3 non-claim row and every normative §4 criterion row;
- per-row `row_id`, `section`, `criterion`, `source`, `coverage_rule`, ordered `evidence_gates`, and `result`;
- `summary` with exact `total/pass/partial/not_run/not_applicable` counts;
- `missing`, exactly the sorted IDs of `not_run` criterion rows, and `incomplete`, exactly the sorted IDs of `partial` plus `not_run` criterion rows;
- `verdict`: `complete` only when every §4 criterion is `pass`; otherwise `incomplete` when the green evidence leaves any criterion partial/not_run;
- the shared gate-set, guarded-step, function-inventory, ACL-inventory, and cleanup-proof identities;
- `receipt_digest` as a one-way link to the receipt;
- `coverage_digest` under the G2 coverage domain.

**Do not bind the whole matrix file digest.** §4f/§5 must later record the receipt and coverage digests; hashing the whole matrix inside coverage would create an impossible digest cycle. Instead, the parser extracts only marked normative rows and hashes their canonical content. Evidence appendices in §4a–§4f and §5 prose are outside that digest. A negative test must prove that changing §4f evidence text does not change `matrix_row_set_digest`, while adding/removing/changing a normative row does.

A `pass_green` receipt is consistent with `coverage.verdict == "incomplete"`: the receipt proves migration acceptance and B7 evidence generation, while remaining G2 criteria stay honestly partial or not_run. Consistency validation requires identical shared identities and run ID, the coverage back-link to the receipt digest, and every coverage evidence gate to exist in the receipt.

### 2.5 Frozen gate specifications for B7

The ordered gate specification is exactly:

| name | literal repository-root command | accepted cases |
|---|---|---:|
| `kernel` | `uv run --frozen python v29/tests/test_cordis_b5_kernel.py` | 96 |
| `install` | `uv run --frozen python v29/tests/test_cordis_install.py` | 188 |
| `pin` | `uv run --frozen python v29/tests/test_cordis_pin.py` | 82 |
| `inverse` | `uv run --frozen python v29/tests/test_cordis_inverse.py` | 405 |
| `events` | `uv run --frozen python v29/tests/test_cordis_events.py` | 1162 |
| `debt` | `uv run --frozen python v29/tests/test_cordis_debt.py` | 136 |
| `concurrency` | `uv run --frozen python v29/tests/test_cordis_concurrency.py` | 493 |
| `operator` | `uv run --frozen python v29/tests/test_cordis_operator.py` | 23 |

The runner executes these commands as argument arrays with `cwd=ROOT`, a scrubbed child environment, captured output, a finite timeout, and no retry. It requires exit 0, no `[not_run]` or `[failed]` terminal line, exactly one terminal `[passed]` line carrying `cases=<expected>` and `vectors_pass=0`, and no duplicate/missing gate. `[park]` lines are not converted to failures or passes; their criterion-level meaning remains whatever the matrix records.

The commands in the receipt are the literal public commands above, not an absolute interpreter path. Raw stdout/stderr is never copied into either document or printed by `accept`; only the parsed status/count and source digest are retained.

### 2.6 Matrix row grammar and result derivation

B7-S2 adds explicit stable IDs and machine-readable bindings to the normative matrix tables. A marked row has:

```text
row_id | section | criterion | source | coverage_rule | evidence_gates | declared_result
```

Rules are closed and deliberately small:

- `not_applicable`: §3 non-claim only; `evidence_gates=[]`; result is always `not_applicable`.
- `none`: no accepted evidence exists; result is `not_run`.
- `all`: every listed gate must pass for `pass`; any not_run bound gate yields `not_run`; any failed gate aborts green document construction rather than introducing a fifth row status.
- `partial`: listed green gates support only `partial`; this rule can never produce `pass`.
- `receipt`: reserved for the D-G2-02 row; it provisionally derives `pass` only when migration/manifest/inventory/cleanup evidence is present and all eight gates are green. That provisional pass becomes evidence only after both documents validate and the persisted bytes revalidate; otherwise `accept` fails and writes no green pair.

The code does not contain a second hand-listed copy of matrix row IDs or criteria. It derives rows and bindings from the marked matrix tables. Unknown IDs, duplicate IDs, malformed bindings, unknown gate references, or a declared green result that disagrees with derived green evidence fail closed. Adding a new normative row therefore requires an explicit matrix binding; it cannot silently disappear from coverage.

Every §3 non-claim and every §4 criterion row must be marked. The `item/value` tables in §4a–§4f are evidence metadata for their parent criterion, not independent criteria; the parser must link their section to the parent row rather than silently treating them as additional coverage rows or allowing an unmarked criterion table. Row results remain exactly `pass`, `partial`, `not_run`, or `not_applicable`.

## 3. Runner integration algorithm

Modify only `_accept_g2_registry` and narrowly scoped G2 helpers in `v29/migrations.py`. Do not edit G1 receipt/coverage builders or validators.

1. **Static phase, no artifacts.** Run `_check_static`, load the G2 registry, run `tools/compose_schema_v2.py --check` without a shell, load/validate the guarded manifest, and parse the marked matrix rows. Any failure prints the existing safe `static_preflight=fail`/`g2_accept=fail` form and writes nothing.
2. **Live migration phase.** Use the existing single `ScratchCluster.create(run_id, "g2-registry")`; check exact server version, apply `1..5,7`, prove replay is empty, validate the G1 prefix and G2 additions, and close the connection before any gate subprocess.
3. **Capture observed identity.** While the live connection is idle between catalog operations, collect the canonical function and effective ACL rows described above. Roll back read-only catalog transactions; do not keep a transaction open across gate execution. Assert expected names/signatures against the frozen baseline plus manifest rather than trusting collected counts.
4. **Finish scratch cleanup.** On leaving the cluster context, require `_cleanup_proof_ok`, including `socket_removed`. Retain only the boolean/numeric proof, never its path.
5. **Missing PostgreSQL short-circuit.** `PostgreSQLUnavailable` before a validated green evidence set prints `g2_accept=not_run ...`, returns 2, runs no remaining gate subprocess, creates no receipt directory, and writes neither document. This behavior is explicit even if a gate such as install would itself return 0 for `not_run`.
6. **Execute gates serially.** Run the eight literal commands in the §2.5 order. A `not_run` classification makes the whole command `not_run`/exit 2 with no artifacts. A failure, timeout, malformed output, wrong count, or unexpected exit makes `g2_accept=fail`/exit 1 with no green pair and no retry. Do not convert parked criterion axes into fake gate passes.
7. **Build and validate in memory.** Set `finished_at`, build receipt and coverage from observed evidence, and call all three G2 validators before any filesystem write. The rule-`receipt` row is provisionally `pass` because all required green inputs now exist; the validators must prove that claim. On validation failure, return 1 and write nothing.
8. **Write through the sole writer.** Write `v29/.scratch/receipts/<run_id>-coverage.json` and then `<run_id>-receipt.json` via `_write_private_json`. Both are canonical UTF-8, untracked, and mode `0600`; the parent is `0700`. `O_EXCL` forbids replacement. A coverage file without its receipt is not a valid completed pair; do not delete or overwrite pre-existing evidence after a write error.
9. **Validate persisted bytes.** Re-read both just-written files, parse canonical JSON, re-run all validators, and verify their modes and the coverage back-link. Any mismatch returns 1 and prints only a safe error type.
10. **Preserve the old success line and add one safe evidence line.** Keep `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass ...` for existing consumers, then print:

    ```text
    g2_evidence=pass run_id=<uuid> gates=8 cases=2585 receipt_digest=<64 hex> coverage_digest=<64 hex> matrix_row_set_digest=<64 hex>
    ```

No private absolute path, socket path, DSN, port, provider value, prompt, content, reasoning, or raw gate output is printed.

B7 persists only a fully validated green pair. Failure and not_run remain command outcomes, not fabricated partial evidence. Synthetic fail/not_run documents exist only in validator tests and are clearly labeled synthetic.

## 4. Validator and negative-matrix requirements

`v29/tests/test_g2_evidence.py` uses synthetic in-memory fixtures and temporary text, with no database or network. It must include at least the following independent cases; each mutation is tested both with a stale digest and, where relevant, with a correctly re-digested outer document so semantic checks cannot hide behind digest failure.

### Receipt structure and live identity

- valid positive receipt and coverage accepted;
- wrong schema, version, gate, profile, command, run ID, timestamps, or verdict rejected;
- applied set includes 6, omits 7, is reordered, has a marked reserved hole, or has the wrong ledger/step digest rejected;
- wrong `server_version_num`, recorded DSN, incomplete replay, or non-green migration flag rejected;
- composer check missing/failed, wrong raw schema digest, wrong manifest digest, wrong step digest, or confused 174/175/live count rejected;
- missing, duplicate, extra, renamed, wrongly owned, wrongly signed, wrong-search-path, or wrong-body-digest function row rejected;
- ACL row missing/duplicated, identity arguments removed, unexpected grant/PUBLIC grant introduced, or ACL digest/count forged rejected;
- cleanup proof with `socket_removed=false`, any other incomplete field, or a forged cleanup digest rejected.

### Gate evidence

- each accepted gate removed in turn rejected;
- duplicate or unknown gate rejected;
- wrong literal command, wrong accepted case count, zero cases, nonzero exit, `fail`/`not_run` claimed under `pass_green`, or stale gate source digest rejected;
- exit 0 plus `[not_run]` output classified as not_run by the runner parser unit test;
- aggregate case total other than 2,585 rejected;
- forged `gate_set_digest` rejected.

### Coverage and cross-document consistency

- a matrix row dropped, duplicated, added, re-IDed, or given altered criterion/binding text rejected;
- a `not_run` or `partial` row claimed as `pass` rejected, even after re-digesting;
- `not_applicable` supplied with gate evidence rejected;
- `all` rule passing with a missing/not_run/failed bound gate rejected;
- `partial` rule upgraded to `pass` rejected;
- wrong summary count, wrong `missing`, wrong `incomplete`, or wrong coverage verdict rejected;
- coverage referencing a gate absent from the receipt rejected;
- run ID, gate-set, step, inventory, ACL, or cleanup identity mismatch rejected;
- wrong/missing `receipt_digest` back-link rejected;
- forged receipt/coverage digest and a digest computed under any G1 or other G2 domain rejected.

### Leakage and storage

For both documents, inject representative nested strings/keys for `postgresql://`, `postgres://`, `host=`, `port=`, `/tmp/v29s-`, `.s.pgsql`, passwords, provider/API keys, Authorization/Bearer values, prompts, content, and reasoning; every case is rejected. The scanner must inspect canonical nested content rather than only top-level notes.

`v29/tests/test_g2_accept.py` additionally proves:

- fault-injected `PostgreSQLUnavailable` returns 2, emits `g2_accept=not_run`, invokes no gate subprocess, and leaves a temporary receipt root nonexistent/empty;
- no artifact is written before validation and no second private JSON writer exists;
- the live public `migrations.accept("g2")` pair has the new schema IDs, validates after re-reading, has directory `0700` and files `0600`, and is ignored by git;
- symlinked parent and pre-existing target are refused by the existing writer without replacement;
- default G1 and `g1-r` branches make no call to the G2 builder/validator.

## 5. Stage table

Two stages are the minimum that preserves disjoint file sets and avoids running the new writer against stale matrix prose. Every stage also runs the complete §8 regression block. No stage edits generated SQL or its manifest.

| stage | goal | exact files the owner may create/modify | literal stage acceptance command (repository root) | dependencies | owner agent |
|---|---|---|---|---|---|
| **B7-S1** | Implement the pure G2 schemas, matrix parser, builders, expected-context validators, eight gate specifications, and synthetic positive/negative matrix. No production behavior changes. | Create `v29/g2_evidence.py`; create `v29/tests/test_g2_evidence.py`. No other path. | `uv run --frozen python v29/tests/test_g2_evidence.py` | I-B7-01/02 row grammar handed off; existing canonical JSON; brief's measured gate counts | **B7-E** (evidence/validator agent) |
| **B7-S2** | Integrate fresh gate execution and observed live identity into the sole G2 accept path; write/re-read the green pair; add wiring/no-PG/storage tests; update matrix §3/§4/§4f/§5, ledger, and README with actual evidence and close D-G2-02 exactly. | Modify `v29/migrations.py`; create `v29/tests/test_g2_accept.py`; modify `docs/reviews/v29-g2-conformance-matrix.md`; modify `docs/reviews/v29-g2-deviation-ledger.md`; modify `v29/README.md`. No other path. | `uv run --frozen python v29/tests/test_g2_accept.py && uv run --frozen python -m v29.migrations accept --profile g2` | B7-S1 green handoff; I-B7-03 fresh output check; I-B7-04 only if ACL identity remains ambiguous | **B7-I** (integration/evidence-docs agent) |

If B7-I finds a defect in either B7-S1 file, it stops that line and returns the finding to the orchestrator. The orchestrator serially sends the fix to B7-E; B7-I does not edit across the boundary.

## 6. Agent assignment and serialization

- RepoPrompt runs **at most one implementation agent at a time**. B7-E finishes and hands off before B7-I starts. “Owner” denotes file authority, not permission for parallel sessions.
- B7-E exclusively owns the pure evidence module and its synthetic test. B7-I exclusively owns the existing orchestrator delta, live/wiring test, and public docs. The sets are disjoint by construction.
- The shared `v29/migrations.py`, the `accept --profile g2` entry, the matrix evidence update, and the final receipt write are the serializing points. Only B7-I may touch them.
- All gate commands and all regression commands run serially. Do not fan out gates to background agents or shells; this also keeps scratch `/tmp/v29s-*` lifecycle and captured output attributable to one run.
- Generated outputs and frozen stub/ACL channels serialize behind their existing composer. Neither agent runs `compose_schema_v2.py --write`, hand-edits its outputs, or changes `tools/cordis_v2_ports.txt`, `tools/port_v24_cordis.py`, `tools/compose_schema_v2.py`, `v29/cordis/schema_v2_base.sql`, or `v29/cordis/schema_v2_adaptations.sql`.
- Both agents leave their work **uncommitted** and do not run `git add`, `git commit`, `git push`, stash, reset, or clean. The orchestrator owns later review and any separate milestone commit decision.

## 7. Handoff contract

### B7-S1 → orchestrator → B7-I

| item | required handoff |
|---|---|
| Artifacts | Uncommitted `v29/g2_evidence.py` and `v29/tests/test_g2_evidence.py`; no runtime receipt is claimed |
| Actual status line | `[passed] v29 g2 evidence contract; cases=<actual> negative_matrix=pass vectors_pass=0` |
| Summary | Exact files touched; stage command and §8 exits; final synthetic row grammar/digest example; any I-B7-01/02 ambiguity still parked; confirmation of no git mutation |
| Entry condition for next stage | Stage command and full §8 block are green, including old `accept --profile g2`, all eight gates, and exact G1 digest |

### B7-S2 → orchestrator

| item | required handoff |
|---|---|
| Runtime artifacts | Private untracked `v29/.scratch/receipts/<run_id>-receipt.json` and `<run_id>-coverage.json`, both mode `0600`, with their run ID and digests; do not paste their contents into public handoff |
| Public artifacts | Uncommitted runner/test/docs changes; matrix §4f/§5 records only commands, statuses, counts, schema IDs, and hashes; ledger states D-G2-02's exact closure and any remaining non-closure |
| Actual status lines | Existing `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass ...`; new `g2_evidence=pass run_id=<uuid> gates=8 cases=2585 receipt_digest=<actual> coverage_digest=<actual> matrix_row_set_digest=<actual>`; `[passed] v29 g2 accept evidence; cases=<actual> missing_pg_no_write=pass mode_0600=pass` |
| G1 status | `migration_accept=pass_green`, `vectors_pass=5`, and the full unchanged `execution_sha256` copied from actual output |
| Summary | Exact files touched; every §8 command exit; coverage totals by result; remaining open criteria/deviations; confirmation that all changes and private evidence are uncommitted/untracked |

A handoff with placeholders, unexecuted commands, or a claimed digest not present in actual output is incomplete.

## 8. Verification gates

### 8.1 Mandatory regression block after **each** stage

Run from the repository root with provider/PG credentials scrubbed as required by `v29/README.md`. This block is deliberately literal; exit 2 is not green.

```bash
set -euo pipefail
uv run --frozen python tools/compose_schema_v2.py --check
python3 docs/designs/v29-g0/validate_g0_artifacts.py
uv run --frozen python -m v29.cli doctor
uv run --frozen python v29/tests/test_g2_evidence.py
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_seam.py
uv run --frozen python v29/tests/test_session.py
uv run --frozen python v29/tests/test_session.py --profile g1-r
uv run --frozen python v29/tests/test_v25_port_conformance.py
uv run --frozen python v29/tests/test_evidence_store.py
uv run --frozen python v29/tests/test_artifact_paths.py
uv run --frozen python v29/tests/test_g2_registry.py
uv run --frozen python -m v29.migrations accept --profile g2
uv run --frozen python v29/tests/test_cordis_b5_kernel.py
uv run --frozen python v29/tests/test_cordis_install.py
uv run --frozen python v29/tests/test_cordis_pin.py
uv run --frozen python v29/tests/test_cordis_inverse.py
uv run --frozen python v29/tests/test_cordis_events.py
uv run --frozen python v29/tests/test_cordis_debt.py
uv run --frozen python v29/tests/test_cordis_concurrency.py
uv run --frozen python v29/tests/test_cordis_operator.py
g1_vector_output="$(uv run --frozen python v29/tests/test_g1_vector_runner.py)"
printf '%s\n' "$g1_vector_output"
[[ "$g1_vector_output" == *"vectors_pass=5"* ]]
[[ "$g1_vector_output" == *"execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978"* ]]
uv run --frozen python -m v29.migrations accept
```

The independent eight commands remain mandatory even though B7-S2's `accept --profile g2` also executes them for receipt binding. This detects both orchestrator parsing bugs and direct gate regressions.

### 8.2 B7-specific final gates

1. `test_g2_evidence.py` positive and every §4 negative case exits 0 with no DB/network.
2. `test_g2_accept.py` fault-injected no-PG case exits/records `not_run` correctly and proves zero writes; its live half returns 2, not a pass, if PostgreSQL 18 is genuinely unavailable.
3. Real `accept --profile g2` exits 0 and prints both required success lines with 8 gates/2,585 cases.
4. Re-read receipt and coverage validate against repository context; both files are mode `0600`, parent `0700`, and `git check-ignore v29/.scratch/receipts/<file>` succeeds.
5. `compose_schema_v2.py --check` exits 0 and produces no diff. No generated output changed in either stage.
6. Coverage rows are exactly the parsed marked §3/§4 set. `not_run`/`partial` remain visible; D-G2-02 closure does not require unrelated rows to be pass.
7. Matrix §4f/§5 and ledger contain only public-safe statuses/counts/hashes and accurately state remaining G2 non-closure.
8. G1 default and `g1-r` acceptance remain green; the vector runner's full execution SHA equals the invariant above. A different value is a hard stop, never a baseline update in B7.

## 9. Parking and criterion-strength rules

### Parking rule

Park immediately on a red gate, an actual count/output mismatch, an unclear matrix root cause, a missing authoritative row binding, an ACL ambiguity, or a second repeated `not_proven` result. Do not keep rerunning the same harness hoping for a different answer.

- Keep the tree green by reverting only the agent's own incomplete owned edits with targeted edits; never use destructive git operations that could remove another agent's work.
- Do not integrate a deliberately red test or claim a stage from static checks alone.
- Record the exact failing command, safe failure type, owned file, and named investigation in the handoff/ledger.
- Missing PostgreSQL is `not_run`/exit 2 and blocks B7 closure; it is not a reason to weaken live criteria or write a receipt.
- After two equivalent failures, stop and escalate the design question rather than producing another evidence report.

### Do not weaken a criterion

No agent may:

- lower an accepted case count, accept a partial count, treat exit 0 alone as pass, or convert `not_run`/`partial` to `pass`;
- remove a matrix row because it lacks a binding, or hash only a convenient subset of normative rows;
- parameterize G1 validators, change the G1 partition/version expectations, or update the frozen execution SHA;
- skip digest recomputation, trust self-declared inventory counts, omit `socket_removed`, or permit artifact overwrite;
- add an ACL/function/manifest exemption, broaden the stub replacement channel, hand-edit generated outputs, or introduce another loader/writer;
- call the G2 gate closed merely because D-G2-02 is closed.

If a criterion itself is believed wrong, that is a separate explicit design amendment with before/after wording and evidence. The implementation agent does not settle it by editing a test, count, matrix status, or validator.

## 10. Deviation policy and closure wording

1. When a B7 constraint cannot be met, stop the affected stage and append a new uniquely numbered G2 deviation after checking the ledger's actual next free ID. Record severity, precise unmet condition, why no safe port exists, and an objectively testable closing condition.
2. An unresolved requirement that prevents the G2 schema/validators/writer from satisfying the brief is severity A and leaves D-G2-02 open. The ledger entry must say exactly which of schema, coverage derivation, validators, negative cases, live write, cleanup proof, or no-PG behavior remains and why.
3. Do not rewrite historical deviation rows to imply they were always closed. Append a dated closure subsection with the actual receipt/coverage schema IDs and digests, commands, and counts.
4. Close **D-G2-02 only when** the new schema IDs/domains and independent validators land, the required negative matrix is green, real `accept --profile g2` writes and revalidates both private artifacts, and the matrix-derived coverage is consistent with the receipt.
5. The new versioned cleanup contract plus `socket_removed=false` negative case also satisfies D-G2-19's stated technical closing condition. The ledger may record that closure only after those exact tests pass; otherwise it remains open with the missing part named.
6. Do not close D-G2-16 from inventory/ACL evidence alone: full role matrix, trigger inventory, and direct-write bypass proof are separate criteria.
7. Public closure text must state remaining coverage (`partial`/`not_run`) and “G2 is not closed” unless every independent G2 criterion has separately passed.

## 11. Definition of done

B7 is done when both stage owners have handed off uncommitted green changes, the real private green pair exists and revalidates, all eight direct gates and the complete regression block are green, the G1 execution SHA is exactly unchanged, the matrix and ledger contain the actual public-safe evidence, and D-G2-02's precise closing condition is recorded as satisfied. Any missing item leaves the slice parked and the deviation open; no substitute narrative or additional evidence bundle is an alternative completion path.
