# V29 G1 Execution Slices — 2026-12-12

Status: **execution-slice plan only**. This document decomposes the already-adjudicated V29 G1 implementation plan into executable slices. It does not implement `v29/`, does not run acceptance, does not amend freeze-indexed G0 artifacts, and does not authorize RepoPrompt or an implementation agent to stage, commit, or push.

Authority: `docs/plans/v29-g1-implementation-plan-2026-12-12.md` is self-contained and controlling. This slice plan resolves execution ownership, ordering, verification entry points, database layering, and stop behavior only. If this file conflicts with that plan, stop and treat the conflict as a planning defect; do not silently follow this file.

## 1. Goal and non-goals

### 1.1 Goal

Map G1 phases P1–P7 into small, independently verifiable slices with stable IDs, dependencies, exclusive write domains, exact verification commands, expected artifacts, database requirements, and stop conditions.

### 1.2 Non-goals

- Redesigning V29 or reopening the adjudicated migration placement.
- Implementing any `v29/` code in this planning change.
- Editing freeze-indexed paths, the freeze index, the signoff package, the G0 deviation ledger, `validate_g0_artifacts.py`, or `validation-summary.json`.
- Applying `0006_wasm`, creating `v29/runtime/schema_v1.sql`, `v29/runtime/migrations.py`, or any `v29/wasm/**` path.
- Modifying `v24/**` through `v28/**`.
- Calling a real provider or opening external IO inside a database transaction.
- Cleaning, resetting, stashing, staging, committing, or pushing the existing dirty workspace from RepoPrompt.

## 2. Fixed interpretation of the authoritative plan

1. G1 applies migration versions **1 through 5 only**. Version 6 is reserved as `0006_wasm` and is deferred. A version-6 marker without a wasm registrar fail-closes as `deferred_unregistered`; a version outside `{1,2,3,4,5,6}` fail-closes as `unknown_higher_version`.
2. `v29/migrations.py` is the only orchestrator and the only module importing `psycopg2`. `python -m v29.migrations accept` is the only public apply entry. Slice-private Python assertions are not public apply modes, flags, environment switches, or loaders.
3. Executable SQL homes are fixed: steps 1–2 in `v29/cordis/schema_v1.sql`, steps 3–4 in `v29/exec/schema_v1.sql`, and step 5 as a delimited constant inside `v29/migrations.py`. Neither step 5 nor step 6 belongs in `v29/exec/schema_v1.sql`.
4. Frozen G0 SQL is read-only derivation/digest input. It is never sent to PostgreSQL.
5. Vector classification remains **5 G1 in-scope, 8 G1 partial/static-only, 35 later-gate**. Every manifest vector remains non-executable. Therefore `vectors.pass` remains **0** even when all G1 checks are green.
6. A green skeleton is only eligible for a conformance note. Coverage verdict is `checks_recorded`, `vector_execution` is `not_run`, and no document may claim that the G1 gate passed or that freeze §4's closed-vector sentence is satisfied.
7. Scratch PostgreSQL acceptance is long-running acceptance, not a LoopX 30-second validator. It uses a private PostgreSQL 18 cluster per case, Unix socket only, no TCP, password, shared server, or pgembed server instance. Missing PostgreSQL 18 yields `not_run`, exit 2, never a skip-as-success.

## 3. Verification instrumentation decisions

These are execution-instrumentation decisions, not changes to the V29 design:

- Internal verification callables may be exposed for slice checks. They return normally on success and raise on failure. They are private implementation details, not public API and not additional CLI/apply entries.
- `v29.migrations._check_static()` is the same no-connect static preflight later used by `accept`; it never creates a cluster, connects, or applies SQL.
- `v29.tests.test_contracts._check_static_contracts()` validates synthetic receipt/coverage fixtures and never calls `accept`.
- Group A test scripts expose `run_checks()` so their single implementation can be reused for coverage accounting. `accept` must not import `test_contracts` if that would create a cycle.
- `v29/cordis/ports.py` is the G1 home for the EvidenceStore port implementation needed by `test_evidence_store.py` and for the checked artifact-path primitive, because the authoritative §4 file list provides no separate evidence module. The G1 fixture-seam shape may be represented in `v29/exec/seam.py` and its tests before this file exists. If a frozen contract is found to require a different path, stop rather than expanding the boundary.
- Full `python v29/tests/test_contracts.py` has the authoritative dual role: static validation first, then live `accept` behavior when PostgreSQL 18 is present and exit 2 when absent. Importing the module must not start acceptance.

## 4. Global hard constraints and stop policy

These constraints apply to every slice:

- **HC-1 Freeze protection:** no edit to freeze-indexed G0 artifacts, the freeze index, signoff package, G0 deviation ledger, validator, validation summary, or `.gitignore`; never run the validator with `--write-summary`.
- **HC-2 Migration boundary:** only apply 0001–0005; `0006_wasm` is deferred; never create `v29/runtime/schema_v1.sql`, `v29/runtime/migrations.py`, or `v29/wasm/**`; never put `0005` or `0006` in `v29/exec/schema_v1.sql`.
- **HC-3 Version boundary:** do not modify `v24/**` through `v28/**`; do not vendor `v25/**`; do not build a production V25 adapter.
- **HC-4 External IO:** no real provider calls; no external IO inside a database transaction; `external_io_count` and `retry_count` remain 0 for the runner.
- **HC-5 RepoPrompt/non-coordinator Git ban:** RepoPrompt and implementation agents do not stage, commit, or push. Only the final coordinator slice may do so after independent review and explicit milestone authorization.
- **HC-6 Red-stop:** any unexpected red test, failed assertion, timeout, cleanup failure, missing required observation, or unexplained workspace change stops promotion. Do not weaken checks, skip live requirements, rerun until green without fixing root cause, or treat `not_run` as pass.
- **HC-7 Vector honesty:** `vectors.pass` stays 0; coverage verdict is `checks_recorded`, never `complete`; no G1 gate-pass claim.
- **HC-8 Scratch hygiene:** `v29/.scratch/**` is untracked runtime output. Scratch data directories are destroyed after receipt writing and verified shutdown. Receipts/coverage are mode `0600` and are never committed.
- **HC-9 Dirty workspace:** do not clean, reset, stash, revert, delete, stage, or commit unrelated existing files. Do not use `git add -A` or `git add .`.
- **HC-10 Secrets:** no DSN, password, port, socket path, data-directory path, provider key, Authorization value, prompt, model content, reasoning, or key material in receipts, reviews, commit messages, or logs.

## 5. Dirty-workspace protection policy

1. At `G1S-00`, record a baseline inventory outside the tracked implementation diff: `git status --short --untracked-files=all`, staged paths, and protected-input digests. The record may live in operator handoff notes or gitignored local notes; it is not authoritative evidence and is never committed.
2. Before and after every slice, compare the worktree against that baseline. New or modified paths must be inside the current slice's write domain, plus untracked `v29/.scratch/**` only for live slices.
3. Any pre-existing dirty or untracked file is read-only context. Do not clean it, revert it, move it, include it in a commit, or use it as a reason for broad staging.
4. If the index already contains unrelated staged work, stop. Do not unstage another worker's content.
5. If a crash leaves `v29/.scratch/pg/**`, the owning live slice removes only that runner-owned data directory after confirming the postmaster is stopped. This is targeted scratch cleanup, not workspace cleaning.

## 6. Database and duration classes

| class | meaning | slices |
|---|---|---|
| `no-db` | Must not connect to PostgreSQL or create a scratch cluster. Verification is quick/static. | `G1S-00` through `G1S-06`, `G1S-09` |
| `scratch-pg18-long` | Requires a private PostgreSQL 18 scratch cluster and is long-running acceptance, not a 30-second validator. | `G1S-07`, `G1S-08` |
| `review-no-db` | Evidence review and quick validators normally need no database; a targeted re-run, if the reviewer requires one, returns to the corresponding scratch slice. | `G1S-10` |
| `git-only` | No database; authorized coordinator index/history operation only. | `G1S-11` |

## 7. Dependency DAG and required sequence

```text
G1S-00
  └─ G1S-01 contracts/envelope/seam/V25 fixture conformance
       └─ G1S-02 EvidenceStore/artifact paths
            └─ G1S-03 gateway/session
                 └─ G1S-04 SQL derivation
                      └─ G1S-05 migration runner
                           └─ G1S-06 CLI doctor/README
                                └─ G1S-07 scratch PG18 live acceptance
                                     └─ G1S-08 authoritative aggregate + conformance note
                                          └─ G1S-09 matrix + deviation ledger
                                               └─ G1S-10 independent review
                                                    └─ G1S-11 coordinator commit/push
```

The chain is serial because files and evidence depend on earlier slices. This ordering preserves the required development sequence:

| required sequence | slices |
|---|---|
| first development slice: contracts/envelope/seam/V25 fixture conformance | `G1S-01` |
| EvidenceStore/gateway/artifact-path/session | `G1S-02`, `G1S-03` |
| SQL derivation/migration runner/CLI doctor | `G1S-04`, `G1S-05`, `G1S-06` |
| scratch PostgreSQL live acceptance and conformance closeout | `G1S-07`, `G1S-08`, `G1S-09` |
| independent Review | `G1S-10` |
| coordinator commit/push | `G1S-11` |

## 8. Slice registry

| slice | phase trace | depends on | database class | primary verification | expected artifacts |
|---|---|---|---|---|---|
| `G1S-00` | P0 | none | no-db | freeze validator + protected digests + workspace baseline | operator baseline note only |
| `G1S-01` | P1–P2 | `G1S-00` | no-db | `test_seam.py`, `test_v25_port_conformance.py` | contracts/seam source + two tests |
| `G1S-02` | P3 | `G1S-01` | no-db | `test_evidence_store.py`, `test_artifact_paths.py` | port/path source + two tests |
| `G1S-03` | P3 + P6 session | `G1S-02` | no-db | `test_session.py` | runtime skeleton + session test |
| `G1S-04` | P4 | `G1S-03` | no-db | structural SQL/registrar checks | two schema files + two registrars |
| `G1S-05` | P4 finish + P5 construction | `G1S-04` + OG-PGBIN | no-db construction | `_check_static()`, `_check_static_contracts()` | `v29/migrations.py`, `test_contracts.py` |
| `G1S-06` | P6 | `G1S-05` | no-db | import + doctor positive/negative | `cli.py`, `v29/README.md`, conditional packaging diff |
| `G1S-07` | P5 proof | `G1S-06` + PG18 available | scratch-pg18-long | `python -m v29.migrations accept` | untracked receipt/coverage; destroyed scratch data |
| `G1S-08` | P7 acceptance | `G1S-07` | scratch-pg18-long | exact §11 aggregate | finalized `v29-g1-conformance.md` |
| `G1S-09` | P7 closeout | `G1S-08` | no-db | closeout consistency checks | conformance matrix + deviation ledger |
| `G1S-10` | independent review | `G1S-09` | review-no-db | boundary/evidence review + quick validators | review verdict in handoff; no extra committed review file |
| `G1S-11` | coordinator packaging | `G1S-10` pass + authorization | git-only | exact staged-list verification, commit, push | one milestone commit/push if authorized |

## 9. Detailed slices

### G1S-00 — Preflight and baseline admission · P0

- **Outcome:** the implementer is following the adopted 1–5/ deferred-6 rule, protected inputs match the approved baseline, and the dirty workspace is inventoried without changing it.
- **Exclusive write domain:** none in the repository. Optional operator notes are outside the committed diff.
- **Read-only inputs:** authoritative implementation plan §§2–4 and §16; freeze index; signoff package; `AGENTS.md`.
- **Database:** none.
- **Verification commands:**
  ```bash
  python3 docs/designs/v29-g0/validate_g0_artifacts.py
  shasum -a 256 docs/reviews/v29-g0-reference-freeze.md \
    docs/designs/v29-g0/validate_g0_artifacts.py \
    docs/designs/v29-g0/validation-summary.json
  git status --short --untracked-files=all
  git diff --cached --name-only
  ```
  Validator exit must be 0 and stdout must contain `overall_status=pass`. The three digests must equal the authoritative constants. `git status` is expected to show pre-existing unrelated files; that is not a failure.
- **Expected artifacts:** no repository artifact. Baseline observations are recorded in operator handoff notes.
- **Stop conditions:** owner veto of OG-0005; digest drift; pre-existing `v29/` content whose ownership or boundary is ambiguous; unrelated staged index content; any request to clean/reset/stash the dirty tree.
- **Hard constraints:** HC-1 through HC-10. In particular, this slice writes nothing and neither confirms nor denies any gate.
- **Done when:** baseline is recorded, OG-0005 default is confirmed, and `G1S-01` may start.

### G1S-01 — Contracts, envelope, seam, and V25 fixture conformance · P1–P2

This is the **first development slice**.

- **Outcome:** canonical identity/envelope rules, closed seam parsing and failure semantics, and V25 fixture-port conformance exist with no database.
- **Exclusive write domain:**
  - `v29/__init__.py`
  - `v29/contracts/__init__.py`
  - `v29/contracts/identity.py`
  - `v29/contracts/envelope.py`
  - `v29/contracts/errors.py`
  - `v29/exec/__init__.py`
  - `v29/exec/seam.py`
  - `v29/exec/obligation.py` — importable skeleton only; no service, connection, or obligation behavior
  - `v29/tests/test_seam.py`
  - `v29/tests/test_v25_port_conformance.py`
- **Read-only inputs:** design §5.2 and frozen `v29-exec-seam/v1`; authoritative plan §5.2–§5.5; V25 public contract text/fixtures as comparison only.
- **Database:** none.
- **Verification commands:**
  ```bash
  uv run --frozen python -c "import v29, v29.contracts.envelope, v29.exec.seam"
  uv run --frozen python v29/tests/test_seam.py
  uv run --frozen python v29/tests/test_v25_port_conformance.py
  ```
  All exit 0. `test_seam.py` covers `ES-CANON-001` encoder rules and `ES-VERSION-001` parser/closed method/field/version behavior plus the fixture replay/stale/conflict slices. `test_v25_port_conformance.py` compares adapter shape and failure semantics on a fixture port.
- **Required check content:** UTF-8 byte ordering, compact canonical encoding, safe integers only, duplicate-key/float/exponent/lone-surrogate rejection, repeat-encoding stability, digest sensitivity, unknown field/version/method fail-closed as `invalid_args` with zero writes; same principal/key/payload replay returns the original receipt with zero retry/external IO; changed payload conflicts and preserves the original receipt; old `expected_version` returns `stale`/`stale_generation` with zero writes.
- **Expected artifacts:** source and tests only; no receipt, no database output, no vector-pass claim.
- **Stop conditions:** need for golden `ES-CANON-001` bytes (OG-GOLDEN), a second envelope, disposition `invalid`, production LedgerPort behavior, copying `v25/**`, any untyped/nonzero write delta, or contract conflict requiring a freeze change.
- **Hard constraints:** HC-1 through HC-10; especially no real provider, no production adapter, no freeze edit, and `vectors.pass` remains 0.
- **Done when:** all three commands exit 0 without a database; fixture slices are recorded as checks only, not vector passes.

### G1S-02 — EvidenceStore port and artifact-path refusal · P3

- **Outcome:** EvidenceStore fail-closed behavior and gateless artifact/evidence path refusal are implemented and verified.
- **Exclusive write domain:**
  - `v29/cordis/__init__.py`
  - `v29/cordis/ports.py`
  - `v29/tests/test_evidence_store.py`
  - `v29/tests/test_artifact_paths.py`
- **Read-only inputs:** design §8.5; authoritative plan §5.3 `RR-003`, §5.4, §8 path hygiene, §13 hard-gate path surface.
- **Database:** none.
- **Verification commands:**
  ```bash
  uv run --frozen python v29/tests/test_evidence_store.py
  uv run --frozen python v29/tests/test_artifact_paths.py
  ```
  Both exit 0. Tests use disposable local fixture directories outside the committed tree.
- **Required check content:** append-only JSONL; directory mode `0700`; file mode `0600`; `O_EXCL` initial create; partial append, unreadable JSONL, malformed/non-canonical record, and digest mismatch fail closed. Path checks reject symlinks, root escapes, and runtime replacement, and prove the executed/used bytes are the same checked and hashed buffer rather than a later reopened path.
- **Expected artifacts:** source and tests only; disposable fixture files are removed by the test harness.
- **Stop conditions:** inability to establish required file semantics on the platform; a mock-only test; opening dispatch/quarantine behavior; treating the path check as `TM-PROC-002`; or discovering that the frozen contract requires a file outside §4.
- **Hard constraints:** HC-1 through HC-10; especially OG-PATH-ID: the artifact-path test remains gateless and names no vector ID.
- **Done when:** both commands exit 0; `RR-003` is only a port fail-closed slice, not a vector pass.

### G1S-03 — Gateway and session stay inert · P3 gateway + P6 session

- **Outcome:** runtime skeleton modules import without opening a database, spawning a process, or calling a provider.
- **Exclusive write domain:**
  - `v29/runtime/__init__.py`
  - `v29/runtime/gateway.py`
  - `v29/runtime/session.py`
  - `v29/runtime/worker.py`
  - `v29/tests/test_session.py`
- **Read-only inputs:** authoritative plan §5.3 `TM-GATE-001`, §5.4 session row, and §13 skeleton scope.
- **Database:** none.
- **Verification command:**
  ```bash
  uv run --frozen python v29/tests/test_session.py
  ```
  Exit 0.
- **Required check content:** importing session/runtime modules opens no `psycopg2` connection; static source/AST inspection finds no direct process spawn and no provider/network call in `gateway.py`; no six-verb success is claimed.
- **Expected artifacts:** runtime skeleton and test only.
- **Stop conditions:** need for a live worker, managed send, local admission, second session authority, runtime migration registrar/schema, or any `OA-*`/`TM-CURSOR-001` behavior.
- **Hard constraints:** HC-1 through HC-10; no provider call and no database connection.
- **Done when:** the command exits 0 and all earlier no-db tests still pass.

### G1S-04 — Executable SQL derivation and domain registration · P4

- **Outcome:** steps 1–4 are derived into domain SQL files, domain registrars declare them, and step placement is structurally correct. This is not yet the full static equivalence proof.
- **Exclusive write domain:**
  - `v29/cordis/schema_v1.sql`
  - `v29/cordis/migrations.py`
  - `v29/exec/schema_v1.sql`
  - `v29/exec/migrations.py`
- **Read-only inputs:** frozen `0001`–`0005` SQL and `security_definer_api.sql`; authoritative plan §§3, 8.1, 9. Reference files are never executed.
- **Database:** none.
- **Verification commands:**
  ```bash
  uv run --frozen python - <<'PY'
  from pathlib import Path
  cases = {
      Path('v29/cordis/schema_v1.sql'): ('0001_cordis_base', '0002_cordis_lifecycle'),
      Path('v29/exec/schema_v1.sql'): ('0003_exec_base', '0004_exec_runtime'),
  }
  for path, steps in cases.items():
      text = path.read_text(encoding='utf-8')
      upper = text.upper()
      for step in steps:
          assert f'-- v29-migration-step: {step}' in text, step
          assert f'-- v29-migration-step-end: {step}' in text, step
      assert '0005_runtime_projection' not in text
      assert '0006_wasm' not in text
      assert 'pgagent_wasm' not in text
      assert 'v29 G0 contract reference only' not in text
      assert '$v29_ref$' not in text
      assert 'CREATE OR REPLACE' not in upper
      assert 'CREATE SCHEMA V29_SESSION' not in upper
  print('sql_structure=pass')
  PY
  uv run --frozen python - <<'PY'
  import v29.cordis.migrations
  import v29.exec.migrations
  print('registrar_imports=pass')
  PY
  ```
  Both exit 0. These structural checks do not replace the full `_check_static()` proof in `G1S-05`.
- **Expected artifacts:** two executable SQL files and two declarative registrar modules. No scratch output and no committed derivation tool.
- **Stop conditions:** OG-0005 veto; need to move step 5/6 into these files; missing or contradictory function binding; reference sentinel retention; `CREATE OR REPLACE`; extra/missing table inventory; or any need to edit frozen reference comments.
- **Hard constraints:** HC-1 through HC-10; no database, no reference SQL execution, no second loader, and no `v29/runtime`/`v29/wasm` path.
- **Done when:** structural checks pass and the files are ready for the single runner's static equivalence validation.

### G1S-05 — Sole migration runner, static equivalence, and contract-test wiring · P4 finish + P5 construction

- **Outcome:** `v29/migrations.py` implements the sole orchestrator and no-connect static preflight; `test_contracts.py` implements §10 schema validation and is wired for later live acceptance. No database is created in this slice.
- **Exclusive write domain:**
  - `v29/migrations.py`
  - `v29/tests/test_contracts.py`
- **Read-only inputs:** authoritative plan §§6–10; `G1S-04` schema/registrar files; approved OG-PGBIN toolchain decision for construction of the scratch locator. The decision does not authorize launching a cluster in this slice.
- **Database:** none during verification; the constructed runner is designed for later private scratch PostgreSQL 18.
- **Prerequisite gate:** **OG-PGBIN** must be resolved before runner construction. See §11.
- **Verification commands:**
  ```bash
  python3 docs/designs/v29-g0/validate_g0_artifacts.py
  uv run --frozen python -c "from v29.migrations import _check_static; _check_static()"
  uv run --frozen python -c "from v29.tests.test_contracts import _check_static_contracts; _check_static_contracts()"
  uv run --frozen python - <<'PY'
  from pathlib import Path
  import re
  hits = sorted(str(p) for p in Path('v29').rglob('*.py')
                if re.search(r'^\s*(import|from)\s+psycopg2\b',
                             p.read_text(encoding='utf-8'), re.M))
  assert hits == ['v29/migrations.py'], hits
  print('single_loader=pass')
  PY
  ```
  All exit 0. `_check_static()` performs the full no-connect §8.1 preflight: freeze/companion digests, reference shape, executable equivalence, 34 stub binding and dollar-quote policy, step-5 catalog restriction, step-6 absence, forbidden shapes, path/buffer discipline, secret scan, and single-loader checks. `_check_static_contracts()` validates synthetic receipt/coverage documents, including the 48-ID 5/8/35 partition, domain-separated digests, `checks_recorded`, rejection of `complete`, empty `later_gate`, or `vectors.pass > 0`.
- **Expected artifacts:** runner and contract test source only. No cluster, no receipt, no coverage output, no live claim.
- **Stop conditions:** unresolved OG-PGBIN; freeze drift; any demand to load reference SQL; applying step 6; moving step 5; need for `CREATE OR REPLACE`; unresolved OG-ORDER/OG-STUB issue; second driver/loader; or inability to keep optional runtime/wasm registrar imports absent-safe.
- **Hard constraints:** HC-1 through HC-10. `python -m v29.migrations accept` remains the only public apply entry; no new flag, environment switch, `test_migrations.py`, or second SQL loader.
- **Done when:** all static commands exit 0 without creating a database.

### G1S-06 — CLI doctor and README · P6

- **Outcome:** clean package import and non-connecting doctor are available; README documents exact operation and evidence limits.
- **Exclusive write domain:**
  - `v29/cli.py`
  - `v29/README.md`
  - conditionally `pyproject.toml` and `uv.lock`, only if the clean frozen import demonstrably fails without a package-table adjustment; empty diff is acceptable and preferred
- **Read-only inputs:** authoritative plan §11 acceptance commands and environment rules; completed `G1S-01`–`G1S-05` source.
- **Database:** none.
- **Environment setup for verification:** unset `DATABASE_URL`, all `PG*` variables, and provider keys without printing their values.
- **Verification commands:**
  ```bash
  uv sync --frozen
  uv run --frozen python -c "import v29, v29.cli, v29.migrations"
  uv run --frozen python -m v29.cli doctor
  sh -c 'out=$(PGDATABASE=v29_doctor_fixture uv run --frozen python -m v29.cli doctor 2>&1); status=$?; case "$out" in *v29_doctor_fixture*) exit 1;; esac; test "$status" -eq 1'
  ```
  The first three exit 0. The negative doctor command exits 1 and must not print the synthetic value. Doctor validates imports, freeze baseline, and absence of PostgreSQL DSN/provider credentials; it does not connect or apply SQL.
- **Expected artifacts:** `v29/cli.py`, `v29/README.md`, and at most a justified packaging metadata diff. README states how to run §11, explains exit 2 for missing PostgreSQL 18, and says a green aggregate is not a G1 gate pass.
- **Stop conditions:** import failure unrelated to package metadata; temptation to add a second database driver or JSON Schema package; doctor needing a connection; README claiming results not yet produced.
- **Hard constraints:** HC-1 through HC-10; no database and no provider credential exposure.
- **Done when:** positive and negative doctor checks pass and all earlier no-db tests still pass.

### G1S-07 — First scratch PostgreSQL 18 live acceptance · P5 proof

- **Outcome:** the complete runner is exercised on private scratch PostgreSQL 18 before the formal aggregate. This is long-running acceptance.
- **Exclusive write domain:** no source writes. The runner may create untracked `v29/.scratch/pg/<run_id>/` and mode-`0600` receipts/coverage under `v29/.scratch/receipts/`.
- **Read-only inputs:** completed runner/tests from `G1S-01`–`G1S-06`; OG-PGBIN locator; authoritative plan §§6–10.
- **Database:** private scratch PostgreSQL 18 cluster; long-running.
- **Verification command:**
  ```bash
  uv run --frozen python -m v29.migrations accept
  ```
  Expected exit 0 when PostgreSQL 18 is available and all checks pass. Exit 2 means PostgreSQL 18 is unavailable/wrong major and the live half is `not_run`; stop before closeout. Exit 1 is red and stops work.
- **Required observations:** five ledger rows for versions 1–5; exact names/digests; same-database replay applies zero SQL and adds zero rows; `deferred_steps` is `["0006_wasm"]`; `six_step_chain_complete` is false; `pgagent_wasm` is absent; wasm roles from `0001` are present and `NOLOGIN`; step-5 catalog, privileges, `proconfig`, stub calls, no-second-authority checks, and all §6.3 negatives pass; scratch data directory is gone after verified shutdown.
- **Expected artifacts:** untracked mode-`0600` receipt and coverage files; no committed scratch artifact.
- **Stop conditions:** missing PG18 (`not_run`), any red case, incomplete negative matrix, retry/repair behavior, TCP/password/shared server use, cleanup failure, socket/data path/DSN/port in receipt, or any claim of vector passage.
- **Hard constraints:** HC-1 through HC-10. This command is not a LoopX 30-second validator and must be given time for repeated initdb/start/stop/cleanup cycles.
- **Done when:** one complete standalone acceptance exits 0 and its evidence is preserved untracked.

### G1S-08 — Authoritative aggregate and conformance note · P7 acceptance

- **Outcome:** the exact §11 aggregate is run on the final candidate bytes, and `docs/reviews/v29-g1-conformance.md` is written from the resulting evidence.
- **Exclusive write domain:**
  - `docs/reviews/v29-g1-conformance.md`
  - untracked runner output under `v29/.scratch/`
- **Read-only inputs:** `v29/README.md`; all source/tests; standalone acceptance evidence; authoritative §10 schema text and §11 command list.
- **Database:** private scratch PostgreSQL 18; long-running.
- **Two-checkpoint write rule:** before running the aggregate, create `docs/reviews/v29-g1-conformance.md` containing the exact §10 schema text in clearly delimited blocks and a result section marked `not_run`. Hash only the schema text for `artifact_digests`, never the whole mutable note. After the aggregate, finalize only the result section while preserving the schema bytes exactly.
- **Verification command (long-running aggregate):**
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
  Exit 0 is required for green closeout. Exit 2 leaves the live half `not_run` and blocks green closeout. Exit 1 is red. The aggregate invokes acceptance twice — once through `test_contracts.py` and once as the final explicit runner command. These are separate private-cluster runs required by the authoritative plan, not the same-database replay check.
- **Expected artifacts:** finalized `docs/reviews/v29-g1-conformance.md`; untracked mode-`0600` receipt/coverage files. The note records command list, counts, verdicts, receipt file SHA-256 and canonical receipt digest distinctly, and explicit non-closure of the G1 gate and D-items.
- **Stop conditions:** schema-text drift, missing PG18, red command, incomplete evidence, cleanup failure, confusion of the two acceptance invocations with replay, or wording that suggests freeze §4 closed vectors passed.
- **Hard constraints:** HC-1 through HC-10. `vectors.pass` remains 0 and verdict remains `checks_recorded`.
- **Done when:** aggregate exits 0, the final conformance note matches the final standalone run's evidence, and protected inputs remain unchanged.

### G1S-09 — Conformance matrix and deviation ledger · P7 closeout

- **Outcome:** the remaining two public closeout documents are completed consistently with the green or `not_run` acceptance evidence.
- **Exclusive write domain:**
  - `docs/reviews/v29-g1-conformance-matrix.md`
  - `docs/reviews/v29-g1-deviation-ledger.md`
- **Read-only inputs:** finalized `docs/reviews/v29-g1-conformance.md`; final receipt/coverage files; authoritative §5 vector mapping and §12 deviation handling.
- **Database:** none.
- **Verification commands:**
  ```bash
  test -s docs/reviews/v29-g1-conformance.md
  test -s docs/reviews/v29-g1-conformance-matrix.md
  test -s docs/reviews/v29-g1-deviation-ledger.md
  python3 docs/designs/v29-g0/validate_g0_artifacts.py
  rg -n '"verdict"\s*:\s*"complete"|vectors\.pass["']?\s*[:=]\s*[1-9]|G1 gate pass(ed)?' \
    docs/reviews/v29-g1-*.md v29/README.md || true
  ```
  The first four commands exit 0. Every `rg` hit must be manually confirmed as an explicit negation or prohibited-example quotation; any affirmative claim is a stop. The reviewer also compares the receipt/coverage digests and counts in the three documents with the actual evidence.
- **Expected artifacts:** matrix with all 48 vector rows plus gateless checks, preserving 5/8/35 classification and `vector_result=not_run`; deviation ledger covering D2 and D4–D10 without closing any of them.
- **Stop conditions:** missing row, incorrect partition, `complete` verdict, vector-pass language, closure of an open deviation, schema/receipt mismatch, or any edit need in G0 artifacts.
- **Hard constraints:** HC-1 through HC-10; no database, no G0 edits, no vector-pass claim.
- **Done when:** all three v29-g1 review files and `v29/README.md` exist and are consistent.

### G1S-10 — Independent Review

- **Outcome:** a reviewer independent of the implementation accepts or rejects the skeleton-conformance evidence.
- **Exclusive write domain:** none in the tracked repository. Reviewer notes stay in operator handoff or gitignored local notes; no additional committed review file is authorized by the G1 file boundary.
- **Read-only inputs:** full candidate diff, all new files (including untracked source files not visible in `git diff`), protected baseline, acceptance command exits, private receipt/coverage files, three review documents, and README.
- **Database:** normally none. Quick no-db validators are re-run. If evidence cannot be substantiated, the reviewer does not sign; the affected scratch slice is re-opened rather than improvising a new review-time database path.
- **Verification commands:**
  ```bash
  git status --short --untracked-files=all
  git diff --check
  python3 docs/designs/v29-g0/validate_g0_artifacts.py
  uv run --frozen python -m v29.cli doctor
  uv run --frozen python v29/tests/test_seam.py
  uv run --frozen python v29/tests/test_session.py
  uv run --frozen python v29/tests/test_v25_port_conformance.py
  uv run --frozen python v29/tests/test_evidence_store.py
  uv run --frozen python v29/tests/test_artifact_paths.py
  ```
  All are expected to exit 0 in the sanitized environment. The reviewer additionally inspects `_check_static()`/`test_contracts` evidence, file modes, receipt/coverage contents, scratch cleanup, path boundary, and non-closure wording. `git diff` alone is insufficient because new files may be untracked.
- **Expected artifacts:** PASS/FAIL verdict with reviewed candidate file list and receipt/coverage digests in coordinator handoff. Any post-PASS byte change invalidates the review.
- **Stop conditions:** missing evidence, changed bytes, affirmative gate-pass/vector-pass wording, secrets or connection details in evidence, scratch residue, boundary violation, or inability to verify a required observation.
- **Hard constraints:** HC-1 through HC-10; reviewer does not stage or commit.
- **Done when:** PASS is recorded and `G1S-11` has explicit authorization; otherwise the owning slice is reopened.

### G1S-11 — Coordinator commit and push · separately authorized only

- **Outcome:** one milestone commit on `main`, pushed by the coordinator, only after review PASS and explicit milestone authorization.
- **Actor boundary:** the coordinator performs this slice. RepoPrompt and implementation agents do not stage, commit, or push.
- **Exclusive write domain:** no source writes; Git index/history only.
- **Database:** none.
- **Preconditions:**
  1. `G1S-08` aggregate exited 0 on the reviewed bytes; an exit-2 `not_run` result is not packaged as a green milestone.
  2. `G1S-10` PASS covers the exact bytes to be committed.
  3. The exact candidate path list is recorded before staging, including whether `pyproject.toml` and `uv.lock` changed.
  4. A separate explicit decision is recorded for each governing plan document. Default: exclude both `docs/plans/v29-g1-implementation-plan-2026-12-12.md` and `docs/plans/v29-g1-execution-slices-2026-12-12.md` from the implementation commit. If either is untracked and the owner wants it tracked, land it only through an explicitly authorized separate packaging decision; do not silently sweep it in.
- **Candidate implementation paths:** all existing §4 implementation/review paths that are part of the reviewed diff:
  - `v29/__init__.py`, `v29/contracts/__init__.py`, `v29/contracts/identity.py`, `v29/contracts/envelope.py`, `v29/contracts/errors.py`
  - `v29/cordis/__init__.py`, `v29/cordis/ports.py`, `v29/cordis/schema_v1.sql`, `v29/cordis/migrations.py`
  - `v29/migrations.py`
  - `v29/exec/__init__.py`, `v29/exec/seam.py`, `v29/exec/obligation.py`, `v29/exec/schema_v1.sql`, `v29/exec/migrations.py`
  - `v29/runtime/__init__.py`, `v29/runtime/session.py`, `v29/runtime/worker.py`, `v29/runtime/gateway.py`
  - `v29/cli.py`, `v29/tests/test_contracts.py`, `v29/tests/test_seam.py`, `v29/tests/test_session.py`, `v29/tests/test_v25_port_conformance.py`, `v29/tests/test_evidence_store.py`, `v29/tests/test_artifact_paths.py`
  - `v29/README.md`
  - `docs/reviews/v29-g1-conformance.md`, `docs/reviews/v29-g1-conformance-matrix.md`, `docs/reviews/v29-g1-deviation-ledger.md`
  - `pyproject.toml` and `uv.lock` only if actually and justifiably modified
- **Never stage:** `v29/.scratch/**`, `prompt-exports/**`, `.egm/**`, unrelated existing untracked files, freeze-indexed G0 material, `v24/**`–`v28/**`, `.gitignore`, or any plan document not explicitly included by the recorded packaging decision.
- **Verification and packaging commands:**
  ```bash
  git status --short --untracked-files=all
  git diff --cached --name-only
  # Stop if the index already contains unrelated work; do not unstage it.
  git add -- <recorded-path-1>
  git add -- <recorded-path-2>
  # ... repeat once per recorded path; never use git add -A or git add .
  git diff --cached --name-only
  git diff --cached --check
  git status --short --untracked-files=all
  git commit -m "v29: add G1 skeleton conformance runner"
  git push origin main
  ```
  The staged list must equal the recorded candidate list exactly. The commit message body should record the independent review verdict and reviewed receipt SHA-256. Hooks must run; no `--no-verify`.
- **Expected artifacts:** one milestone commit and normal push if authorized. Packaging does not close deviations or turn skeleton conformance into a gate pass.
- **Stop conditions:** absent explicit authorization, review mismatch, unexpected staged path, hook failure, push rejection, divergence requiring rebase decisions, secrets in staged bytes, or any request for force-push/history rewrite. On push rejection, fetch/inspect and stop for the user rather than force-pushing.
- **Hard constraints:** HC-1 through HC-10; especially path-by-path staging and no broad add.
- **Done when:** commit and push succeed under explicit authorization, or the slice remains unexecuted because authorization is absent.

## 10. Owner and execution gates

| gate | decision needed by | adopted default in this plan | stop condition |
|---|---|---|---|
| OG-0005 | before migration SQL/runner files are written | authoritative default: apply 1–5; step 5 embedded in `v29/migrations.py`; step 6 deferred | owner rejects the default in writing; fallback is freeze-path amendment, not the rejected 1–6 placement |
| OG-PGBIN | before `G1S-05` runner construction and again before `G1S-07` live acceptance | **resolved by coordinator**: copy the verified relocatable PostgreSQL 18.4 installation at `/Users/wxl/Projects/pgembed/src/pgembed/pginstall` into runner-owned scratch storage; execute only copied binaries; never connect to a shared/pgembed server instance | missing/wrong-major copied binaries, failed provenance/layout verification, or pressure to use PATH/service/shared instance |
| OG-ORDER | before G2 numbering, not G1 behavior | G1 refuses versions outside 1–6 and does not apply 6 | any attempt to invent version 7, reuse 6 for Cordis, or apply 0006 to keep integers contiguous |
| OG-STUB | before replacing a stub body | versions 1–5 keep `v29.g1.not_implemented` | full business bodies or `CREATE OR REPLACE` inside 1–5 |
| OG-PATH-ID | whenever artifact-path test is proposed as vector evidence | remains gateless | retargeting it to `TM-PROC-002` without freeze change |
| OG-GOLDEN | whenever `ES-CANON-001` bytes are proposed | `bytes_pinned` stays false; no invented corpus bytes | pinning bytes without freeze change |
| OG-PLAN-PACKAGING | before `G1S-11` staging | default excludes both governing plan documents from the implementation commit | plans untracked and no explicit packaging decision, or attempt to sweep them into broad staging |
| SG-COMMIT-AUTH | before `G1S-11` | commit/push only under explicit milestone authorization after review PASS | absent/withdrawn authorization |

## 11. PG18 binary-source decision (OG-PGBIN)

Resolved by the coordinator under the owner's explicit V29 G1 development authorization. The authoritative plan forbids shared/TCP/pgembed server instances but does not name a binary source; the coordinator selected the existing verified relocatable PostgreSQL 18.4 installation rather than creating a new owner gate.

Decision content:

1. Source/provenance: `/Users/wxl/Projects/pgembed/src/pgembed/pginstall`, an existing local relocatable installation.
2. Copying is permitted into runner-owned `v29/.scratch/pg/<run_id>/` storage; only copied binaries may be executed.
3. The runner must verify `postgres`, `initdb`, `pg_ctl`, and `createdb` are present and executable in the copied tree and that `pg_config`/`postgres --version` resolve to that tree.
4. Major version 18 is checked before any DDL; PostgreSQL 18.4 is the verified local version.
5. Absence or wrong major produces exit 2/`not_run`, never a rewrite, PATH fallback, service connection, shared pgembed instance, or skip-as-success.

Prior V26 copied-binary practice is operational precedent only. Prior V28 use of a shared server helper is a negative precedent and remains forbidden.

## 12. Internal tensions found and how this slice plan handles them

| tension | handling |
|---|---|
| `test_contracts.py` has a dual static/live role but P1–P7 did not assign its owner. | `G1S-05` owns creation and static validation; `G1S-08` is the first slice that runs its standalone live path inside the exact aggregate. Importing it never starts acceptance. |
| The §11 aggregate invokes acceptance through both `test_contracts.py` and the final `python -m v29.migrations accept`. | Treat as two authoritative independent private-cluster runs, not a redundant mistake and not the same-database replay check. They make acceptance long-running. |
| `artifact_digests` includes schema text committed in the G1 conformance note, but the final note can only be written after acceptance. | `G1S-08` uses a two-checkpoint write: schema text first with `not_run`, then final results while preserving schema bytes. Hash only schema text. |
| Freeze §4 says closed vectors pass; D2 says vectors are non-executable. | Preserve both truths: green skeleton means `checks_recorded`, `vectors.pass=0`, and explicit non-satisfaction of the closed-vector sentence. |
| Scratch output is untracked but `.gitignore` may not be edited. | Keep `v29/.scratch/**` visible in status, never stage it, and enforce path-by-path staging. |
| EvidenceStore has no dedicated §4 module path. | Execution decision places the G1 port implementation in `v29/cordis/ports.py`; any contrary frozen requirement stops work rather than expanding the boundary. |
| PostgreSQL 18 binary source is unspecified while shared server instances are forbidden. | OG-PGBIN is resolved by the coordinator: copy the verified local PostgreSQL 18.4 relocatable install into private scratch storage; never reuse a shared server. |
| Plan-document packaging is unspecified and the implementation plan says implementation is a later change. | Default exclusion from implementation commit; explicit coordinator/owner packaging decision required. |

## 13. Final acceptance criteria for executing these slices

Implementation may be considered ready for coordinator packaging only when all are true:

- `G1S-00` through `G1S-10` completed in order, with red-stop discipline preserved.
- The exact §11 aggregate exited 0 on the reviewed bytes.
- `v29/README.md`, `docs/reviews/v29-g1-conformance.md`, `docs/reviews/v29-g1-conformance-matrix.md`, and `docs/reviews/v29-g1-deviation-ledger.md` exist and are consistent with actual evidence.
- Receipt and coverage are mode `0600`, contain no forbidden secret/connection fields, and remain untracked.
- Scratch data directories are destroyed; no `v29/.scratch/**` is staged.
- `vectors.pass` is 0, coverage verdict is `checks_recorded`, and no artifact claims G1 gate passage.
- Protected G0 bytes and `v24/**`–`v28/**` are unchanged.
- Independent review passed the exact candidate bytes.
- The coordinator has an exact path list and explicit commit/push authorization; staging is path-by-path with no broad add.

## 14. References

Authoritative:

- `docs/plans/v29-g1-implementation-plan-2026-12-12.md`
- `docs/reviews/v29-g0-reference-freeze.md`
- `docs/reviews/v29-g0-signoff-package.md`
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`
- `docs/designs/v29-authority-matrix.md`
- `docs/designs/v29-g0/sql/README.md` and frozen SQL/vector artifacts (read-only)
- `AGENTS.md`

Non-authoritative execution-format precedents:

- `docs/plans/v25-m1-m4-repair-plan-2026-12-07.md`
- `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`
- `docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md`

Operational PostgreSQL precedents, read-only and non-authoritative:

- `v26/w2/harness/toolchain.py` and `v26/w4/harness/pg_scratch.py` — copied/pinned binary and private scratch lifecycle precedent
- `v28/tests/harness.py` — negative precedent because it uses the shared server-helper model forbidden for G1
