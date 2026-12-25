# V29 G5 Production Admission / Trust Chain — Implementation Plan (2026-12-26)

**Status:** implementation plan only. No code, no SQL, no migration, no gate was run by this plan.
Planning baseline HEAD: `36a21c2` (v29: freeze pgagent:component declaration carrier v1 (scoped G0)).

**Execution deviation (recorded at S0, tree `e91ddcb`).** G4R landed as version 13
`0013_runtime_successor_ready` before this plan ran. O-2's own rule — do not take a used
number — assigns wasm admission to **version 14**, step `0014_wasm_admission`. The unknown-version
probe moves from 14 to **15**. `G5_REQUIRED_VERSIONS = G4R_REQUIRED_VERSIONS ∪ {14}` =
`1..5,7..14`. Catalog `depends_on` stays `(1, 7)`. Version 13 remains the runtime successor.
Version 6 stays deferred and unregistered. Profiles `g1` through `g4r` keep their exact sets.
The G1 `v29/wasm` directory-absence predicate is replaced by the semantic rule that the g1
profile still registers exactly `1..5` and does not load version 14. G4R's successor gate
hard-coded `14 not in MIGRATION_CATALOG` (`unknown_probe_14`); that assertion moves to 15
in the same S0 commit. The rejection stays: the next free version is unregistered. Later
sections that still say version 13 / `0013_wasm_admission` / probe 14 mean this corrected
assignment.
Previous plan-level evidence is `docs/designs/v29-g5-v26-reuse-decision-2026-12-21.md`; the frozen
declaration carrier is `docs/designs/v29-g5-pgagent-component-declaration-v1.md` plus the three
carrier files under `docs/designs/v29-g0/pgagent-component/`.

This plan covers **only** the production admission fact authority and the approval binding that
consumes it. It does not plan the G5 executor, step receipts, budget/firewall vectors, or G7 host
imports; those have explicit entry conditions in §11.

## 1. State of play (verified against this tree)

| Fact | Evidence |
|---|---|
| `v29/wasm/**` does not exist | `ls v29/wasm` fails on this tree |
| Declared write boundary for G5 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1113` (G5 row) |
| Registered migration versions are 1–5 and 7–12 | `v29/migrations.py:164-177` |
| Version 6 (`0006_wasm`) is catalogued `sparse=True, deferred=True, g1_required=False` | `v29/migrations.py:170`; `G2_RESERVED_HOLE_VERSIONS` at `:198` |
| The unregistered "unknown version" probe is **13** | `v29/migrations.py:5717`; `v29/tests/test_contracts.py:1493-1502`, `:1553-1558` |
| A gate exists that fails if a *registered* version is used as an unknown probe | `v29/tests/test_g3_registry_catalog.py:22-39,104-107,120-131` (probe must be `max(registered)+1`) |
| G1 static preflight forbids `v29/wasm` on disk and forbids a wasm registrar | `v29/migrations.py:1507`, `:1615` (inside `_check_static` at `:1597`) |
| `_check_static` is also on the G2 acceptance/evidence path | `v29/migrations.py:6177` (`_prepare_g2_static_context`) |
| A post-G1 function-bearing step needs a per-version guarded branch | `v29/migrations.py:2053-2056`; guarded validators at `:5150`, `:5034`, `:5228`, `:5253` |
| The guarded-function scanner matches only `v29_<x>.<fn>` | `v29/migrations.py:5122` (`_GUARDED_FUNCTION_RE`) |
| Wasm registrar binding exists as an *optional* import | `v29/migrations.py:220`, `:620-629` |
| A registrar module is located relative to its own `__file__` and schema files use `-- v29-migration-step:` markers | `v29/migrations.py:763-781`, `:582-611` |
| Only `v29/migrations.py` may import psycopg2 | `v29/migrations.py:1584-1594` |
| `pgagent_wasm` is absent from every live profile's expected schema set | `v29/migrations.py:3181-3187`, `:5426-5429` |
| `v29_wasm_extension_owner`, `v29_wasm_executor`, `v29_wasm_receipt_writer` already exist as NOLOGIN roles | `v29/cordis/schema_v1.sql:19-22`, `:31-36` |
| G3 owns `v29_exec` as `v29_exec_owner`; no business role holds table DML on ledger tables | `v29/exec/schema_v1.sql:2-10`; `v29/tests/test_g3_sql_role_audit.py:46-56` |
| G2/G4 own `v29_cordis` as `v29_cordis_executor`; sole command receipt authority is `v29_cordis.requests` | `v29/cordis/schema_v1.sql:39-42`, `:593-620`; `v29/runtime/schema_v1.sql:155-185` |
| `v29_cordis.operator_approvals` is a **compensation** approval keyed `approval_ref`, not an artifact approval | `v29/cordis/schema_v1.sql:114-133`; `v29/g3_vector_runner.py` usage |
| `v29_cordis.approval_issue`, `approval_get`, `approval_revoke` are `v29_operator`-only and currently routed through the G3 `apply_approval` path | `v29/cordis/schema_v1.sql:179-232`; `v29/exec/schema_v3.sql:1455-1473` |
| There is no cross-schema foreign key anywhere in G2/G3/G4 | `v29/exec/schema_v1.sql:291-294`; `v29/cordis/schema_v1.sql:137-138` |
| No table in v29 uses RLS | no `ROW LEVEL SECURITY` match under `v29/` or `docs/designs/v29-g0/sql/` |
| `sha256(bytea)` is already used in SQL | `v29/exec/schema_v3_base.sql:229-235` (`payload_digest_v2`) |
| Frozen carrier digests must not change | `docs/reviews/v29-g0-pgagent-component-declaration-freeze.md` §2 |
| G0 root freeze index pins `0006_wasm.sql` candidate bytes | `docs/reviews/v29-g0-reference-freeze.md:54` |

### 1.1 What the frozen carrier already settles

The four carrier files fix, for admission facts:

- the single top-level `pgagent:component` custom section, closed canonical JSON schema, and the
  `canonical-by-admission + raw-byte commitment` rule
  (`docs/designs/v29-g5-pgagent-component-declaration-v1.md:26-40, 86-119`);
- the four digest domains (`section`, `surface`, `expected-wit`, `admission-context`) under one
  `ASCII(domain) || 0x00 || length-prefixed payload` framing
  (`profile-v29-wasm-admission-profile-v1.md:55-155`);
- the singleton frozen parser coordinate
  `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0` and fail-closed behaviour for any
  other coordinate (`profile…:39-53`);
- the six-part admission binding tuple and R1–R10 invalidation rules
  (`profile…:194-211, 213-237`);
- the expected WIT input shape and decision order
  (`expected-wit-contract-v1.md:17-39, 108-125`);
- the admission decision table `binding_sufficient_for_admission`
  (`expected-wit-contract-v1.md:127-147`);
- the seven normative limits (`limits-v29-wasm-admission-profile-v1.md:18-26`).

### 1.2 What the carrier explicitly does **not** settle, and this plan must

The carrier says so itself (`docs/designs/v29-g5-pgagent-component-declaration-v1.md:256-266`):

1. no production admission persistence, migration or approval exists (profile R8);
2. expected-WIT content commitment has no repository home beyond the digest definition;
3. parser upgrade / old-fact invalidation has no enforcement point;
4. capabilities vocabulary is out of scope (admits only an empty `capabilities` array for core).

## 2. Goal, non-goals, done-when

**Goal.** Make an admission fact and an approval fact durable, single-writer, replayable and
re-derivable on PostgreSQL 18.4, so that a later G5 executor can refuse to enter a guest unless an
approved admission exists for the exact bytes it is about to load — without creating a second
approval authority, a second receipt authority, or opening migration version 6.

**Non-goals (hard).**

- No guest execution, no step receipt, no query log, no budget/firewall vector (G5 executor stage).
- No host import, capability handle, query handle, callback/reentry (G7).
- No capability policy vocabulary or `policy_digest` authority decision (P5). This plan does not
  create a policy table and does not let approval silently acquire policy semantics (O-8, §12).
- No parser upgrade, no cross-parser-version stability claim, no “V1 happens to match” credit.
- No author, publisher or provenance proof: an artifact digest and a surface digest cannot prove a
  producer; the 2026-12-25 spikes already recorded old/new ABI sharing identical raw bytes
  (`docs/reviews/v29-g5-spikes-summary.md:104-109`).
- No `v26/**` reuse into the production path; v26 stays consult material
  (`docs/designs/v29-g5-v26-reuse-decision-2026-12-21.md:50`).
- No opening, renumbering, editing or applying version 6, and no edit to any frozen G0/G1/G2/G3/G4
  SQL, manifest, digest constant or evidence document.
- No executor architecture decision (pgrx vs Python cdylib); see §11.3.

**Done when** every gate in §9 passes on a clean tree, two consecutive clean runs agree, and the
closeout artifacts in §10 exist.

## 3. Design decisions

Each decision names the frozen constraint it derives from and the alternative it rejects.

### D1 — Where the expected WIT contract lives, and what it is

**Decision.** An expected WIT contract is a **repository artifact package**, not a table and not a
manifest field:

```text
v29/wasm/pgagent_wasm/contracts/<contract_id>/
  expected.wit          # raw WIT document bytes (the only digest input for expected_wit_source_digest)
  contract.json         # closed object: contract_id, package, version, world, abi_coordinate,
                        #   expected_wit_source_digest, expected_surface_digest,
                        #   parser_coordinate, surface_model_version, profile_id, limits_profile_digest
  provenance.md         # human record: who declared it, against which WIT source, which toolchain run
```

- `contract_id` is `package@version#world`, i.e. the `abi_coordinate` from the carrier
  (`profile…:80`). It is a directory name and a diagnostic label only; it is never an identity
  input on its own (`expected-wit-contract-v1.md:57-59`).
- `expected_wit_source_digest` is recomputed from `expected.wit` bytes per
  `expected-wit-contract-v1.md:65-74`, and `expected_surface_digest` is recomputed by resolving
  `expected.wit` under the **singleton** parser coordinate and encoding with `V29SURF`/model 1.
  `contract.json` stores them, but the stored value is a pin, not the authority.
- The package is versioned by bytes and immutable in place. A change to any expected contract
  produces a **new directory**; the old one is left untouched. There is no “refresh digest” path —
  the same rule the carrier freeze index states for its own four files
  (`docs/reviews/v29-g0-pgagent-component-declaration-freeze.md:40-46`).

**Why the repository and not the database.** The declaration carrier binds `expected_wit_source_digest`
and `expected_surface_digest` into the admission fact but deliberately does not store the source
(`expected-wit-contract-v1.md:14-15`). If the expected contract lived only in a DB row, then the row
would be the thing proving itself; there would be no independent bytes to re-resolve. A file in the
tree is auditable by `git`, re-resolvable at verification time, and its digest is a fact about a
reviewed artifact rather than about a database state.

**Why not a G0 freeze now.** The carrier freeze is explicitly scope-limited and root G0 is
`candidate / not signed` (`docs/reviews/v29-g0-reference-freeze.md` §2). Adding a *fifth* frozen file
to that scoped index would change a document whose digest is itself pinned, and the scoped index pins
exactly four rows (`docs/designs/v29-g0/validate_pgagent_component_freeze.py:27`, `EXPECTED_ARTIFACTS = 4`).
So the contract package pins its own expectations, and the **first** expected contract
(`pgagent:fiber-core@1.0.0#fiber`) is registered as a G5 artifact under `v29/wasm/**`, governed by a
G5-owned pin table and manifest (§4.3, §4.0). If a future gate needs it in a G0 freeze, that is a new scoped freeze
index, not an edit to the existing one.

**Reference value the plan fixes now** (computed while writing this plan from the design §6.1
world, `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:362-368`; WIT raw bytes are 117 bytes,
LF-terminated, no BOM):

```text
expected_wit_source_digest = 88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc
expected_surface_digest    = <must be produced by the pinned resolver; NOT computed by this plan>
```

The source digest is reproducible by hand: `sha256("v29-wasm-admission-profile-v1/expected-wit" || 0x00 || expected.wit)`.

**Provisional caveat.** This value is only valid for the exact byte layout assumed above — the
package line, one blank line, the world block, LF line endings, no BOM, one trailing newline
(117 bytes). Any layout change (a comment line, CRLF, no trailing newline) produces a different
digest. It is therefore a *starting* constant for the S1 fixture, not a frozen requirement: the
authoritative value is whatever the committed `expected.wit` hashes to, and the S1 gate must
recompute and compare rather than hard-code this number. It is recorded so a reviewer can check the
framing by hand before any code exists.

The **surface** digest is deliberately left to a gate to produce, because computing it requires the
locked wasm-tools/wit-parser coordinate and a `V29SURF` encoder — a plan must not hand-fake it.

**Rejected alternatives.** (a) Store the expected WIT text in a DB column: self-proving, and puts a
contract document under transaction control. (b) Trust a manifest's `imports`/`exports` strings: the
carrier says manifest strings are not identity inputs (`expected-wit-contract-v1.md:57-59`).
(c) Use parser-synthesised names such as `root:component`: same prohibition. (d) Let the admission
API accept an expected surface payload inline in the request: it would let a caller supply both
sides of the comparison, collapsing the independent check.

### D2 — How the admission API refuses a self-proving comparison

The admission request carries **references, not digests to trust**:

```text
admission_request = {
  v, profile_id, schema_id, schema_version, parser_coordinate, surface_model_version,
  artifact_digest,                 # caller's claim; recomputed and compared inside
  expected_contract_id             # resolves to the repository package of D1
}
```

Inside the writer the sequence is fixed and has no short-circuit:

1. resolve the expected contract package for `expected_contract_id` from the **G5 contract manifest**
   (a reviewed digest list, §5.4) and fail closed if the id is absent or its manifest digest does not
   match the recorded repo bytes;
2. re-resolve `expected.wit` under the singleton coordinate to obtain the expected surface payload;
   a resolver that is absent or whose coordinate differs is
   `unsupported_parser_coordinate` and rejects **without** writing an `admitted` row;
3. compute `expected_wit_source_digest` and `expected_surface_digest` from those bytes and compare
   with the package pin;
4. compute `artifact_digest` from the exact raw component bytes and compare with the request claim;
5. run the declaration checks in the carrier's order (limits → strict JSON → root fields → schema →
   schema version → profile → component identity → imports → exports → capabilities → canonical byte
   equality), then the binding checks (identity triple, name sets, full canonical payload, digest
   re-check) per `expected-wit-contract-v1.md:108-125`;
6. only then write one `admitted` row with the six-part tuple of profile R5
   (`profile…:222-224`).

Steps 1–5 are the reason the declaration cannot self-certify: the expected side comes from checked-in
bytes, not from the artifact under test, and the actual side comes from the raw bytes, not from a
manifest or from the declaration itself.

### D3 — Old/new ABI with identical raw bytes (provenance ambiguity)

The 2026-12-25 spike already recorded that an old-ABI and a new-ABI component can share the same
`artifact_digest` and even the same `surface_digest`, with a different declaration identity, and that
neither digest proves which WIT producer wrote the bytes
(`docs/reviews/v29-g5-spikes-summary.md:104-109`).

**Decision.** Provenance ambiguity is **not** resolved by digest and MUST NOT be papered over. It is
resolved by two facts that are already in the binding tuple:

- the admission row's primary key includes the full context (`profile_id`, `schema_version`,
  `parser_coordinate`, `surface_model_version`, `expected_contract_id`, `abi_coordinate`), so the two
  relabels are **distinct rows**: same `artifact_digest`, different `abi_coordinate` /
  `expected_wit_source_digest`;
- approval binds a **single** `admission_id`, not a digest pair. Approving the new label therefore
  does not approve the old one, even though both digests match.

The plan therefore states plainly: an admission or approval is a statement about *this label under
this context*, and a re-label with identical bytes must be re-admitted and re-approved. Any future
claim of “same digest therefore same plugin” is out of scope and must not be made.

### D4 — Admission facts live in `pgagent_wasm`; approval facts live in `v29_cordis`

**Decision.** Two different schemas, for two different reasons.

- `pgagent_wasm.artifact_admissions` — a catalog fact about component bytes. Schema owner
  `v29_wasm_extension_owner`, consistent with the authority matrix §2 row for `pgagent_wasm` and
  with the three roles that already exist (`v29/cordis/schema_v1.sql:19-22`).
- `v29_cordis.wasm_artifact_approvals` — an approval fact. Schema owner `v29_cordis_executor`,
  consistent with authority matrix §2 which assigns "policy/approval" to `v29_cordis`, and with the
  P5 draft's placement (`docs/plans/v29-capability-policy-v1-draft-2026-12-15.md:153-163`).
  Step 13 is a `wasm`-domain migration that owns objects in two schemas; this is not new — step 10
  creates `v29_cordis.apply_approval` inside an `exec`-domain migration
  (`v29/exec/schema_v3.sql:1455-1473`).

**Why not approval in `pgagent_wasm`.** The 0006 candidate puts `artifact_approval` in
`pgagent_wasm` (`docs/designs/v29-g0/sql/0006_wasm.sql:86-110`), which the authority matrix
contradicts (`docs/designs/v29-authority-matrix.md:28,30`) and which P4 called out as a conflict
requiring an explicit amendment (`docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md:83`). Putting
artifact approval in the one schema that already owns approval vocabulary keeps "one approval
schema" true. Step 13 therefore **does not** create `pgagent_wasm.artifact_approval`, and creates no
approval FK — the disposition O-1 (copy-on-write vs in-place) is settled for this plan by never
materializing the candidate object at all.

**Why not `operator_approvals`.** `v29_cordis.operator_approvals` is a compensation approval keyed
by `approval_ref` matching `^v29-approval:<uuid>$` and bound to `run_id + obligation_id +
compensation_policy_id` (`v29/cordis/schema_v1.sql:114-133`). Reusing it would force an artifact
approval to carry a run and an obligation, and would mix two unrelated confirmation semantics into
one table. The new table is disjoint by name, columns, and writer.

**No second approval authority** is argued three ways and each is a gate assertion in §9:

1. `v29_cordis.operator_approvals` is compensation-only; its issuer `v29_cordis.apply_approval`
   keeps its existing behaviour in `v29/exec/schema_v3.sql` untouched;
2. no table anywhere except `v29_cordis.wasm_artifact_approvals` can assert "this artifact is
   approved": admission rows have no approval column and no approval state, and the admission tables
   carry a `CHECK`/column-freeze that forbids such columns;
3. approval is written only by its narrow functions; no role holds INSERT/UPDATE on the table
   directly (§5.2).

### D5 — What SQL can re-verify, and what it cannot

The carrier's semantic digests (`section_digests` for `imports`/`exports`/`capabilities`,
`surface_digest`) require `wasmparser`/`wit-parser` at the singleton coordinate. That resolver is
not in PostgreSQL, and this plan does not put it there (that is the architecture question in §11.3).

So the admission writer is split by what each layer can prove:

| Check | Layer B (SQL writer) | Layer A (pinned resolver, host side) |
|---|---|---|
| exact byte length ≤ 65,536 (`binary_size_limit`) | **yes** — `octet_length` | yes |
| `artifact_digest = sha256(raw bytes)` | **yes** — recomputed from the `bytea` argument | yes |
| `expected_wit_source_digest` | **yes** — recomputed from the pinned `expected.wit` bytes in the contract package, compared against the package pin | yes |
| `admission_context_digest` | **yes** — recomputed from the five profile-identity fields (profile §3.5) | yes |
| unique top-level `pgagent:component` section and its raw record | **yes** — bounded top-level section scan in SQL, no nested descent, so a nested same-name section is correctly not counted (carrier §1.2) | yes |
| `section_digests.pgagent_component` | **yes** — recomputed from that record with the carrier framing | yes |
| strict canonical JSON of the declaration payload | **yes** — a strict byte scan and re-encode, following the G3 `strict_canonical_scan` precedent (`v29/exec/schema_v3_base.sql:98`) | yes |
| declaration identity triple, `schema`/`schema_version`/`profile`, imports/exports/capabilities **names** | **yes** — parsed from the canonical payload, then compared to the request and to the contract package identity | yes |
| `section_digests.imports` / `.exports` / `.capabilities` | **no** | yes |
| `surface_digest` and full resolved-surface equality | **no** | yes |
| `binding_sufficient_for_admission` | **no** — recorded as resolver output, refused if the resolver coordinate is not the singleton | yes |

**Consequences the plan must state plainly.**

- A layer-B-only admission is weaker than a full one: it proves the bytes, the carrier, the
  declaration and the expected source, but it cannot prove the resolved surface. Therefore any row
  records `resolver_coordinate` and `resolver_digest` (the binary digest of the resolver used) and
  the writer **refuses** any resolver coordinate other than the singleton (`unsupported_parser_coordinate`).
  The admission is only as strong as “that resolver, on those bytes”; a gate pins the resolver
  binary digest.
- Full re-verification (surface equality) remains an executor/load-time obligation and is **not**
  claimed by this plan (§11.1 entry condition).
- Layer B's wasm section scan and strict JSON are product code written against tracked fixtures and
  their own gate (§8, S3/S4) — not taken on trust from the spike.

**Rejected alternative.** Do no SQL-side re-verification and record whatever the host computed. It
would make the admission fact a pure assertion by its writer, with only `artifact_digest`
independent. Given the carrier's whole point is refusing self-proving declarations, the writer must
at least independently re-derive everything reachable without the parser.

### D6 — Where an approval sits relative to G3 permits and G4 run/session

Admission and approval are **catalog facts about bytes**, not execution facts. Therefore:

- neither is a G3 `execution_records` / `dispatch_boundaries` / `external_obligations` row, and
  neither touches `permit` custody (permits are never stored in SQL —
  `v29/exec/schema_v1.sql:31`, `v29/exec/ledger.py:114-120`);
- neither is a G4 `runs` / `session_bindings` / `successor_readiness` row, and neither writes
  `v29_cordis.requests` (the single command receipt authority,
  `v29/cordis/schema_v1.sql:593-620`);
- a later executor maps `effect_id` → `external_execution_id` → host-generated `step_execution_id`
  through the adapter, per design §4.3 (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:174-181`);
  this plan supplies only the **read** endpoint that executor will call with an approved
  `admission_id`, and nothing in the identity chain is minted here.

The write-up of which identity is minted where is §6.

## 4. Data model and DDL draft (candidate; not applied)

All names below are the plan's proposal. The SQL file must live at
`v29/wasm/pgagent_wasm/sql/schema.sql` with a single `-- v29-migration-step: 0013_wasm_admission`
delimited section, because the registrar resolves the schema path relative to the module file
(`v29/migrations.py:763-781`) and the catalog entry declares `sql/schema.sql`
(`v29/migrations.py:170`).

### 4.0 Schema creation and privilege baseline (single step, single transaction)

Step 13 is the first statement in any profile that creates the `pgagent_wasm` schema, so it owns
the schema and its baseline privileges. The statement set mirrors the 0006 candidate's §schema
block (`docs/designs/v29-g0/sql/0006_wasm.sql:12-21`, `:255-285`) with one deliberate difference —
no `artifact_approval` table and no approval FK exist (§D4):

```sql
CREATE SCHEMA pgagent_wasm AUTHORIZATION v29_wasm_extension_owner;
REVOKE ALL ON SCHEMA pgagent_wasm FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA pgagent_wasm TO v29_migration_admin;
GRANT USAGE ON SCHEMA pgagent_wasm TO v29_runtime, v29_loader_admin, v29_wasm_executor,
  v29_wasm_receipt_writer, v29_readonly, v29_cordis_executor;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_wasm_extension_owner IN SCHEMA pgagent_wasm
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_wasm_extension_owner IN SCHEMA pgagent_wasm
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;
```

Notes that must not be dropped:

- `v29_cordis_executor` needs `USAGE` on `pgagent_wasm` because the approval functions in
  `v29_cordis` are `SECURITY DEFINER` with `search_path = v29_cordis, pgagent_wasm, pg_catalog` and
  read the admission row to re-validate it;
- **no** `CREATE` grant to `v29_loader_admin` — it writes only through the API functions (§5);
- the schema must be created in the same transaction as the ledger marker, which the orchestrator
  already enforces per step (`v29/migrations.py:2043-2064`), so a failed step leaves no schema;
- every table additionally gets `ALTER TABLE ... OWNER TO v29_wasm_extension_owner` and
  `REVOKE ALL ... FROM PUBLIC`, matching the candidate's ownership discipline
  (`docs/designs/v29-g0/sql/0006_wasm.sql:54`, `:83`).

### 4.1 `pgagent_wasm.artifact_admissions` (admitted facts only)

```text
admission_id                  uuid PRIMARY KEY            -- uuid5 over the determinism key
admission_context_digest      text NOT NULL               -- profile §3.5, 64 hex
profile_id                    text NOT NULL               -- 'v29-wasm-admission-profile-v1'
schema_id                     text NOT NULL               -- 'v29-wasm-admission-declaration-v1'
schema_version                integer NOT NULL           -- 1
parser_coordinate             text NOT NULL               -- singleton literal
surface_model_version         integer NOT NULL           -- 1
artifact_digest               text NOT NULL               -- sha256(raw component bytes)
expected_contract_id          text NOT NULL               -- 'pgagent:fiber-core@1.0.0#fiber'
expected_wit_source_digest    text NOT NULL               -- sha256(domain || 0x00 || expected.wit)
abi_coordinate                text NOT NULL               -- package@version#world
component_package             text NOT NULL
component_version             text NOT NULL
component_world               text NOT NULL
surface_digest                text NOT NULL               -- resolver output
section_digests               jsonb NOT NULL              -- closed 4-key object
resolver_coordinate           text NOT NULL               -- must equal parser_coordinate
resolver_digest               text NOT NULL               -- pinned resolver binary digest
admitted_at                   timestamptz NOT NULL DEFAULT now()
admitted_by                   text NOT NULL               -- session_user of the writer
```

Constraints that carry meaning (not just types):

```text
UNIQUE (admission_context_digest, artifact_digest, expected_contract_id,
        expected_wit_source_digest, abi_coordinate)          -- the determinism key
CHECK  (parser_coordinate = 'wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0')
CHECK  (resolver_coordinate = parser_coordinate)
CHECK  (profile_id = 'v29-wasm-admission-profile-v1' AND schema_id = 'v29-wasm-admission-declaration-v1'
        AND schema_version = 1 AND surface_model_version = 1)
CHECK  (admission_context_digest = <the profile §3.5 recomputation from the five fields>)
CHECK  (artifact_digest ~ '^[0-9a-f]{64}$' AND surface_digest ~ '^[0-9a-f]{64}$' AND ...)
CHECK  (section_digests is a closed object whose key set is exactly
        {pgagent_component, imports, exports, capabilities}, each ^[0-9a-f]{64}$)
CHECK  (abi_coordinate = component_package || '@' || component_version || '#' || component_world)
```

Guarantees enforced structurally:

- **append-only**: `BEFORE UPDATE OR DELETE` trigger that raises, following the existing
  `reject_append_only_change()` pattern (`v29/cordis/schema_v2.sql:6478-6480`), **plus** no UPDATE or
  DELETE grant to any role including the API owner. A trigger rather than REVOKE alone matches the
  G4 note that immutability is "trigger + owner-only write path"
  (`v29/cordis/schema_v1.sql:808-810`);
- **no approval surface**: no column whose name matches `approval|approved|policy|grant|revoked`;
  this is an explicit gate assertion (`test_g5_role_audit.py`, S3), and it is what makes the P4 rule "admission
  facts are not approval authority" mechanically checkable;
- **no `policy_digest`**, per `docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md:109-110`.

### 4.2 `pgagent_wasm.artifact_admission_rejections` (failure evidence)

Needed because profile §4 says a rejection must produce **no** `section_digests`/`surface_digest`
and that an `artifact_digest` on a rejection is evidence but "MUST NOT be consumed, written into an
admission fact, or used for approval binding". Putting rejections in the same table would either
force nullable digest columns on admitted facts or blur that rule, so they get their own table:

```text
rejection_id           uuid PRIMARY KEY
admission_context_digest text NOT NULL
profile_id / schema_id / schema_version / parser_coordinate / surface_model_version   -- as above
artifact_digest        text NULL          -- allowed as evidence; NULL when not computable
expected_contract_id   text NULL
reason_code            text NOT NULL      -- closed set from carrier §7 (plus the SQL-only codes below)
detail                 jsonb NOT NULL     -- closed diagnostics object; no digests of rejected surfaces
rejected_at            timestamptz NOT NULL DEFAULT now()
rejected_by            text NOT NULL
```

Constraints: append-only trigger; `surface_digest` and `section_digests` columns **do not exist**
(the rule is enforced by absence, not by a NOT NULL); no function anywhere reads this table for an
authorization decision. `reason_code` is a closed `CHECK` list of the carrier §7 codes plus the
SQL-only codes this plan adds: `binary_size_limit`, `declaration_size_limit`,
`unexpected_component_section_count`, `admission_conflict`, `resolver_coordinate_unsupported`.

### 4.3 `pgagent_wasm.expected_wit_contracts` (the pin table)

A reviewed, append-only index of the expected contract packages of D1:

```text
contract_id                 text PRIMARY KEY          -- 'pgagent:fiber-core@1.0.0#fiber'
expected_wit_source_digest  text NOT NULL
expected_surface_digest     text NOT NULL
parser_coordinate           text NOT NULL
surface_model_version       integer NOT NULL
package / version / world   text NOT NULL each
contract_document_digest    text NOT NULL             -- sha256 of the contract.json bytes in the repo
registered_at / registered_by
```

Read-only to the admission and approval writers; write path is its own narrow registration
function, called only by the migration/loader role. Its rows must equal the repository packages —
a gate recomputes each package's digests and fails on drift (`test_g5_expected_contract.py`,
S1). This table is the
"独立内容承诺" the parent contract requires to be bound: the admission row stores
`expected_wit_source_digest` and `expected_contract_id`, and the writer refuses unless the row is
present and its stored digests recompute from the repository bytes.

### 4.4 `pgagent_wasm.admission_verifications` (read-side audit of re-checks)

Optional and cheap; records that a later caller re-verified an admission against bytes it was about
to load (`admission_id`, `recomputed_artifact_digest`, `verdict`, `checked_at`, `checked_by`).
Recommendation: **defer** it to the G5 executor stage so this plan's write surface stays minimal;
the verify function returns the verdict without writing. Noted as O-7.

### 4.5 `v29_cordis.wasm_artifact_approvals`

```text
approval_id                 uuid PRIMARY KEY          -- uuid5 over (admission_id, grant_seq)
admission_id                uuid NOT NULL              -- logical ref to pgagent_wasm.artifact_admissions
admission_context_digest    text NOT NULL
profile_id                  text NOT NULL
schema_id                   text NOT NULL
schema_version              integer NOT NULL
parser_coordinate           text NOT NULL
surface_model_version       integer NOT NULL
artifact_digest             text NOT NULL
expected_contract_id        text NOT NULL
expected_wit_source_digest  text NOT NULL
abi_coordinate              text NOT NULL
surface_digest              text NOT NULL
section_digests             jsonb NOT NULL             -- the closed 4-key snapshot, bound
approved_by                 text NOT NULL              -- session_user of the writer
approved_at                 timestamptz NOT NULL DEFAULT now()
state                       text NOT NULL DEFAULT 'active'   -- active | revoked | superseded
state_changed_at            timestamptz
state_reason                text                        -- closed set
superseded_by               uuid                        -- logical ref to another approval row
revoked_by                  text
```

- **all binding columns are immutable** after insert (column-freeze trigger in the
  `guard_immutable()` style, `v29/cordis/schema_v2.sql:1101-1213`); only
  `state/state_changed_at/state_reason/superseded_by/revoked_by` may change, and only via the
  narrow functions — `active → revoked` and `active → superseded`, never back;
- `UNIQUE (admission_id) WHERE state = 'active'` (partial unique index) gives "at most one active
  approval per admission" without a receipt table;
- **no policy columns** (no `policy_digest`, no `policy_version`, no expiry) — see O-8, O-9;
- `CHECK` that the eight bound digests/identities are non-null 64-hex / literal profile identity,
  and that `admission_context_digest` equals the recomputation from the five profile fields;
- **no cross-schema FK** to `pgagent_wasm` — matching the repo rule that cross-schema references
  are logical and re-validated (`v29/exec/schema_v1.sql:291-294`). The approve function performs
  the re-validation inside its transaction (§7.2).

`approval_id = uuid5(NAMESPACE_URL, "v29-wasm-approval:" || admission_id || ':' || grant_seq)` where
`grant_seq` is `1 + max(grant_seq)` for that admission — so a re-approval after a revoke is a new
row and the partial unique index still holds.
## 5. Writers, functions, ACL and GRANT matrix

### 5.1 Functions (all SECURITY DEFINER, fixed `search_path`, closed `bytea` envelope)

Wasm-domain functions, owned by `v29_wasm_extension_owner`, in
`pgagent_wasm` with `SET search_path = pgagent_wasm, pg_catalog`:

| Function | Signature | Execute granted to | What it does |
|---|---|---|---|
| `artifact_admit` | `(bytea) → bytea` | `v29_loader_admin` | validate + write one `admitted` row, or one rejection row; replay/conflict (§7.1) |
| `artifact_admission_get` | `(bytea) → bytea` | `v29_loader_admin`, `v29_readonly` | read one admission by `admission_id` (closed response) |
| `artifact_admission_verify` | `(bytea) → bytea` | `v29_wasm_executor`, `v29_loader_admin` | re-derive the layer-B checks for an `admission_id` against caller-supplied raw bytes; returns a verdict, writes nothing |
| `expected_contract_register` | `(bytea) → bytea` | `v29_migration_admin` | append one contract pin row; only the migration/loader role |
| `artifact_admission_rules()` | `()` returns `bytea` | public read of constants | returns profile identity, coordinate, limits — so gates can assert one source of truth |

Approval-domain functions, owned by `v29_cordis_executor`, in `v29_cordis` with
`SET search_path = v29_cordis, pgagent_wasm, pg_catalog`:

| Function | Signature | Execute granted to | What it does |
|---|---|---|---|
| `wasm_artifact_approve` | `(bytea) → bytea` | `v29_loader_admin` | re-validate the named admission + recompute its digests from passed-in bytes; insert one `active` row or replay/conflict |
| `wasm_artifact_approval_get` | `(bytea) → bytea` | `v29_loader_admin`, `v29_readonly`, `v29_wasm_executor` | read one approval by `approval_id`, or the active approval for an `admission_id` |
| `wasm_artifact_approval_revoke` | `(bytea) → bytea` | `v29_loader_admin` | `active → revoked`, one update, no rebinding |
| `wasm_artifact_approval_supersede` | `(bytea) → bytea` | `v29_loader_admin` | `active → superseded` pointing at a new approval row |
| `wasm_artifact_approval_require` | `(bytea) → bytea` | `v29_wasm_executor` | the executor-facing gate: given `admission_id` + digests, return approved/denied; **no write** |

Every function that can write follows the existing G3/G4 body discipline: input is a canonical
`bytea` envelope, output is a canonical `bytea` response with a closed disposition
(`committed | replay | conflict | refused`), all inputs re-checked with a strict canonical scan, and
the `search_path` is fixed in the function attribute (the shape asserted by
`AM-SEARCHPATH-001` and by the G1 static check at `v29/migrations.py:1436-1459`).

### 5.2 Who may write what (the authorization table)

| Object | `v29_wasm_extension_owner` | `v29_migration_admin` | `v29_loader_admin` | `v29_cordis_executor` | `v29_wasm_executor` | `v29_wasm_receipt_writer` | `v29_runtime` | `v29_operator` | `v29_readonly` |
|---|---|---|---|---|---|---|---|---|---|
| `pgagent_wasm.artifact_admissions` | DDL | – | **API only** (`artifact_admit`) | – | – | – | – | – | SELECT |
| `pgagent_wasm.artifact_admission_rejections` | DDL | – | **API only** (same function) | – | – | – | – | – | SELECT |
| `pgagent_wasm.expected_wit_contracts` | DDL | **API only** (`expected_contract_register`) | SELECT | SELECT (re-validate) | SELECT | – | – | – | SELECT |
| `v29_cordis.wasm_artifact_approvals` | – | – | **API only** (`approve/revoke/supersede`) | DDL | **API only** (`approval_require`, `approval_get`) | – | – | – | SELECT |
| `pgagent_wasm` schema | owner | USAGE, CREATE | USAGE | USAGE (for the re-validation read) | USAGE | USAGE | USAGE | – | USAGE |

Mechanically:

- **no table-level INSERT/UPDATE/DELETE grant** to `v29_loader_admin`, `v29_wasm_executor`,
  `v29_runtime` or `v29_operator` — the only write path is the narrow functions. This mirrors the
  assertion the G3 role audit makes for `v29_exec` (`v29/tests/test_g3_sql_role_audit.py:46-56`)
  and the G2 audit for `v29_cordis`;
- the functions are `SECURITY DEFINER`, owned by the schema owner, hence they can write the table
  while the caller cannot — the existing Cordis/G3 shape
  (`v29/runtime/schema_v1.sql:1262-1323`);
- `REVOKE ALL ... FROM PUBLIC` on every new table and function, plus
  `ALTER DEFAULT PRIVILEGES ... REVOKE ALL ON TABLES/FUNCTIONS FROM PUBLIC`
  (the existing pattern at `docs/designs/v29-g0/sql/0006_wasm.sql:282-285` and
  `v29/cordis/schema_v1.sql:168-175`);
- the pre-existing roles `v29_wasm_executor` and `v29_wasm_receipt_writer` need no change: the
  executor gets EXECUTE on two read functions and nothing else; the receipt writer gets nothing at
  this stage (receipts are G5-executor scope, not this plan);
- **no RLS**: nothing in v29 uses row-level security, and the authz model here is role + function,
  matching every other schema. A gate asserts no `ROW LEVEL SECURITY` under `pgagent_wasm`.

### 5.3 Things that must be refused (gate-enumerable)

- direct `INSERT/UPDATE/DELETE` by `v29_loader_admin`, `v29_wasm_executor`, `v29_runtime`,
  `v29_operator`, `v29_readonly` — permission denied;
- `UPDATE`/`DELETE` by the schema owner as well (trigger), so "history rewriting" is not possible
  even by a compromised owner connection: append-only is a property of the table, not of the grant;
- `artifact_admit` called by `v29_wasm_executor` — must be no EXECUTE;
- any admission row carrying an approval column — structurally impossible and asserted by a
  catalog gate;
- any approval row whose `admission_id` has no `admitted` admission row — refused inside
  `wasm_artifact_approve` (no FK, so the check is procedural and must be gated);
- an approval for a *rejected* admission — refused by the same check, and asserted negative;
- `expected_contract_register` by anyone but `v29_migration_admin`;
- writing `pgagent_wasm.*` from any `v29_exec`-domain function, and writing `v29_cordis.*` from any
  wasm-domain function other than the listed ones.

## 6. Identity wiring: what this plan mints, and what it only references

### 6.1 Minted here

| Identity | Minted by | Type | How derived |
|---|---|---|---|
| `admission_id` | `artifact_admit` | `uuid` | `uuid5(NAMESPACE_URL, "v29-wasm-admission:" \|\| admission_context_digest \|\| ':' \|\| artifact_digest \|\| ':' \|\| expected_contract_id)` — deterministic, so a replay resolves to the same id |
| `rejection_id` | `artifact_admit` | `uuid` | `uuid5(NAMESPACE_URL, "v29-wasm-rejection:" \|\| admission_context_digest \|\| ':' \|\| artifact_digest \|\| ':' \|\| expected_contract_id \|\| ':' \|\| reason_code)` — one row per (key, reason) |
| `approval_id` | `wasm_artifact_approve` | `uuid` | `uuid5(NAMESPACE_URL, "v29-wasm-approval:" \|\| admission_id \|\| ':' \|\| grant_seq)` |
| `admission_context_digest` | recomputed by both writers | `text` (64 hex) | profile §3.5 exactly |

`uuid5` with a `NAMESPACE_URL`-style fixed namespace and a domain-prefixed string is the pattern the
repo already uses for `external_execution_id` / `boundary_id` / `session_id`
(`v29/runtime/session.py:111-117`, `v29/exec/ledger.py:609`), so ids stay evidence-free and
recomputable.

### 6.2 Consumed, never re-minted

| Existing identity | Owner | Relationship to this plan |
|---|---|---|
| G3 `effect_id` (`uuid`) | `v29_cordis.effects` (written by `v29_cordis.advance`) | **not touched**. Only a future executor uses it, mapped through the adapter (design §4.3) |
| G3 `external_execution_id` (`text`) | `v29_exec.external_obligations.external_execution_id` | **not touched**; no FK, no write |
| G3 `attempt` / `fence` / `generation` | `v29_exec` ledger + `owner_incarnations` | **not touched**; this plan never reads or writes them |
| G3 permit material | in-process only, never in SQL (`v29/exec/schema_v1.sql:31`) | **not touched**; admission/approval are not permits |
| wasm `step_execution_id` (`uuid`) | host-generated by the future executor | **not minted here**; the plan only says the executor must generate it, not accept it from a caller |
| G4 `principal` (`text`, `session_user`) | `v29_cordis.requests.principal` | read for `admitted_by` / `approved_by` audit columns only |
| G4 `session_id` / `run_id` / `driving_generation` | `v29_cordis.session_bindings` / `runs` | **not touched**; no FK, no copy |
| `v29_cordis.requests` receipt | single command-receipt authority | **not written**; these functions are not session verbs and must not become a second receipt store |

### 6.3 The mapping the future executor must implement (documented, not built here)

```text
run_id / attempt / generation        (G4 v29_cordis, read-only)
   └─ effect_id                      (v29_cordis.effects, by Cordis)
        └─ external_execution_id     (v29_exec, by the G3 adapter)
             └─ step_execution_id    (host-generated in the G5 executor)
                  └─ approved admission_id  ← this plan's read endpoint
```

`wasm_artifact_approval_require(request)` is the seam: it takes `admission_id` plus the digests the
executor recomputed from the bytes it is about to load, and returns `approved` only if (a) an
`active` approval exists for that `admission_id`, (b) every bound digest equals the recomputed one,
and (c) the approval's profile identity equals the current singleton. It writes nothing, mints no
identity, and never authorizes a permit — it answers one question.

### 6.4 Proof of "no second authority" (the four assertions)

1. **No second ledger.** No new table has `receipt`, `request_key`, `execution_id`, `attempt`,
   `fence` or `generation` columns; names asserting execution identity are absent by a catalog gate.
2. **No second approval authority.** `v29_cordis.operator_approvals` keeps its compensation-only
   shape and writer untouched; only `v29_cordis.wasm_artifact_approvals` is read by
   `wasm_artifact_approval_require`.
3. **No second session/run authority.** No new table has `session_id` or `run_id`; neither writer
   touches `v29_cordis.requests`, `session_bindings`, `runs`, or `successor_readiness`.
4. **No second writer for any existing fact.** Step 13 creates new objects only; it contains no
   `ALTER TABLE` on an existing table (assertable by scanning the step buffer, and by the existing
   guarded-step forbidden-writes check at `v29/migrations.py:5243-5250`).

## 7. Replay, conflict, revocation, invalidation

### 7.1 `artifact_admit` replay and conflict

Under `pg_advisory_xact_lock` keyed on the determinism key (the pattern used by G3's obligation
receipts, `v29/exec/schema_v3_adaptations.sql:146-156`), in one transaction:

1. scan the canonical envelope; malformed ⇒ `refused` with a closed reason, zero writes;
2. recompute the context digest and the layer-B checks of D5;
3. compute `admission_id`;
4. if an `admitted` row with that id exists and every recorded digest equals the recomputed ones ⇒
   return `replay` with the stored row (no write, no new timestamp);
5. if a row with the same determinism key exists but any recorded digest differs ⇒
   `conflict` — zero writes. (This cannot normally happen because the key includes the digests; the
   branch exists for the anti-forgery case where a caller supplies a digest claim and a different
   one is recomputed, which is refused earlier as `artifact_digest_mismatch`, and for a truncated
   or edge-case identity collision, which must fail closed either way.)
6. if a rejection row exists for the same (context, artifact_digest, contract, reason) ⇒ return
   `replay` of the rejection (rejections are also stable results);
7. otherwise insert exactly one row (`admitted` or rejection) and return `committed`.

**Terminality.** A rejection is terminal for that determinism key: a later `artifact_admit` with the
same bytes and a *different* parser coordinate is a different key, hence a different row (profile
R10: both rows remain valid in their own context, neither supersedes the other). A rejection can
never be turned into an admission by UPDATE — the admission path would have to insert a new row
under a key that no rejection exists for, which is exactly the "different profile/coordinate" case.

### 7.2 `wasm_artifact_approve` preconditions

In one transaction, under a lock keyed on `admission_id`:

1. recompute the context digest and confirm the singleton coordinate;
2. read the `pgagent_wasm.artifact_admissions` row by `admission_id` **and** re-run the layer-B
   checks against the raw bytes passed in the request, requiring exact equality of `artifact_digest,
   expected_wit_source_digest, admission_context_digest, abi_coordinate, surface_digest,
   section_digests` with the stored row; absent row ⇒ `refused` (`admission_required`); digest drift
   ⇒ `refused` (`admission_digest_mismatch`). This is the "approved-before-admission is impossible"
   rule made procedural, since there is no FK;
3. refuse if the admission row is not `admitted` (i.e. a rejection id was passed);
4. if an `active` approval already exists for this `admission_id` with identical bound digests ⇒
   `replay` of that row; with different bound digests ⇒ `conflict`;
5. otherwise insert one `active` row and return `committed`.

**Approval before admission is a refused call, not a repair path.** No function in this plan accepts
"approve these digests" without a matching admitted row.

### 7.3 Revocation, supersession, invalidation

| Event | Effect | What is NOT done |
|---|---|---|
| `wasm_artifact_approval_revoke(approval_id, reason)` | row becomes `revoked`; `wasm_artifact_approval_require` returns `denied` immediately | no bound column changes; no new row; no admission change |
| `wasm_artifact_approval_supersede(old, new_admission_of_review)` | old row `superseded`, `superseded_by` set; new approval must be created by a separate `approve` (which itself requires an admitted row) | no implicit re-approval of the same digests; no rebinding |
| parser coordinate / profile identity changes | nothing is rewritten. New admissions are written under a new `admission_context_digest`; old rows stay valid in their old context (profile R6/R10) | no “reuse old digest”, no in-place digest refresh |
| artifact bytes change under the same path | a new `artifact_digest`; no row exists; `require` returns `denied` | no mtime/size shortcut; there is no path column at all |

Revocation is deliberately **not** a G3/G4 concern: an approval is a catalog fact. If an in-flight
execution already began under a now-revoked approval, that is the executor's problem and per
`P5-G5-REVOKE-007` it must be decided at the action boundary; this plan records the approval state
change and no more.

### 7.4 Serialization and concurrency

- admission writes serialize on an advisory xact lock over the determinism key; approval writes on
  a lock over `admission_id`; both are transaction-scoped, so a rollback releases them;
- two concurrent `artifact_admit` calls for the same bytes: one commits, the other sees the row and
  returns `replay` — or, if its transaction started earlier, the unique index on the determinism key
  forces the second to fall back to the replay branch after re-reading; a gate must run this race
  both orders (`test_g5_trust_chain_matrix.py`, T10–T12, S5);
- two concurrent `wasm_artifact_approve` calls: the partial unique index
  (`UNIQUE (admission_id) WHERE state = 'active'`) makes the loser either replay (same digests) or
  conflict;
- concurrent `approve` + `revoke`: the `FOR UPDATE` row lock on the approval row orders them; the
  gate runs both orders and requires “revoke wins if committed first; approve sees revoked and
  creates a fresh row only if it re-reads”.

## 8. Stages, exclusive file sets, gates

Seven stages, ordered so that no stage depends on an unresolved decision. Each stage owns files
exclusively; nothing outside its "exclusive set" is modified by it. All paths are future paths; the
plan creates none of them.

**Sequential ownership of the one SQL file.** `v29/wasm/pgagent_wasm/sql/schema.sql` is a single
file whose one step-13 section grows stage by stage: S1 creates it (schema + grants of §4.0), S2
adds the admission tables and `artifact_admit`, S3 adds the remaining wasm functions, S4 adds the
approval functions in `v29_cordis`, S5 adds the verify/require bodies. Stages may not run in
parallel against it; each stage's commit must leave `ddl_manifest.json` (`step_sha256` and
`functions[]`) regenerated and the manifest gate of S2 green. This is the only shared file across
stages, and it is shared by *sequence*, not by concurrency.

### S0 — Registry unfreeze for a wasm-domain version (prerequisite, no acceptance claim)

*Why first:* three registry facts block any wasm file from existing or applying:

1. the G1 static preflight fails on any `v29/wasm` directory (`v29/migrations.py:1507`; only that
   one line breaks — the `wasm_registrar_present` assertion at `:1615` stays green because the `g1`
   allowed-version filter drops step 13 before the module can set the flag,
   `v29/migrations.py:773-774`, `:910-911`);
2. a function-bearing post-G1 step enters the guarded path (`v29/migrations.py:2018-2033`,
   `:2053-2056`), whose `else` branch is `_validate_g2_guarded_step` — it requires the manifest
   version to equal the step version (`:5256-5260`) and the manifest to be the Cordis one, so a
   version-13 step would be rejected unless it gets its own branch **and** its own manifest;
3. the guarded-function scanner regex matches only `v29_<x>.<fn>`
   (`v29/migrations.py:5122`, `_GUARDED_FUNCTION_RE = r"...FUNCTION\s+(v29_\w+\.\w+)..."`), so
   every `pgagent_wasm.*` function in step 13 would be **invisible** to the existing inventory
   checks. A wasm-step validator must therefore carry its own scanner; silently reusing
   `_scan_guarded_step_functions` would yield an empty observed set and either pass vacuously or
   reject the step.

Exclusive set:
- `v29/migrations.py` — catalog entry for version 13 (see below), `G5_REQUIRED_VERSIONS` + both
  profile dicts (`:199-214`), the profile whitelist at `:839`, the `_check_profile_registration`
  branch (`:793-831`), a new guarded dispatch branch at `:2053-2056` plus its validator and
  manifest loader (pattern: the g4v2 branch at `:5228` and loader at `:5199`), a wasm-namespace
  scanner beside `:5125`, the constant `G5_GUARDED_MANIFEST_PATH`, and the probe bump at `:5717`;
- `v29/wasm/pgagent_wasm/ddl_manifest.json` (new) — the reviewed **function inventory** of step
  13 (not to be confused with `expected_contract_manifest.json`, which pins expected-WIT contract
  file digests in S1), same shape as `v29/runtime/guarded_ddl_manifest.json` and `v29/cordis/guarded_projection_manifest.json`
  (`schema`, `version`, `step_name`, `step_sha256`, `functions[]`, `owner`);
- `v29/tests/test_contracts.py` — probe bump at `:1493-1502` and `:1553-1558`;
- `v29/tests/test_g3_registry_catalog.py` — only if its `max(registered)+1` rule needs `13 → 14`
  (it computes `max(registered)+1` dynamically at `:123`, so it should need no change; a gate run
  confirms);
- `v29/tests/test_g5_registry.py` (new) — the wasm profile shape gate.

Because the manifest records `step_sha256`, every later change to step 13 in S2–S5 must regenerate
it — the same discipline the G3 composer enforces with `--check`
(`v29/tests/test_g3_registry.py:44-46`).

**Version choice: 13, not 10.** The strategy document's `10=G5`
(`docs/plans/v29-development-strategy-2026-12-18.md:83`) was written before 10/11/12 were taken by
the additive G3/G4 contract successors (`v29/migrations.py:174-176`). Registering 13 keeps those
three assignments untouched and moves the unknown-version probe to 14 in one place. This is a
mechanical consequence, not a preference — and it is the same move D-G4-02 recorded for 9→10
(`docs/reviews/v29-g4-deviation-ledger.md:29-51`).

**The static `v29/wasm` absence check.** `v29/migrations.py:1507` and `:1615` are G1-profile
assertions. S0 replaces them with the semantic form D-G4-02 already established: the G1 profile view
must still register exactly `1..5` and must not load 13 — the *rule* is preserved, the *filesystem*
predicate goes. Without this, S1 cannot even create the directory. The change must be recorded in
the G5 deviation ledger as a probe/registry maintenance item, exactly like D-G4-01/D-G4-02, and must
not change any G1 digest constant (`G1_EXECUTABLE_SHA256_BY_VERSION`, `v29/migrations.py:230-236`).

Gate: `uv run --frozen python -m v29.migrations accept` still prints
`migration_accept=pass_green`, `accept --profile g2` still prints `g2_accept=pass`, and
`v29/tests/test_g3_registry_catalog.py`, `test_g2_registry.py`, `test_g3_registry.py`,
`test_settlement_projection.py` still pass unchanged. Also `v29/tests/test_g5_registry.py` proves:
version 13 entry shape, domain `wasm`, and version 6 remains unregistered in every profile.

**Dependency edge.** The catalog `depends_on` for 13 is `(1, 7)` — the true direct prerequisites:
step 1 creates the cluster roles (`v29_wasm_extension_owner`, `v29_wasm_executor`,
`v29_wasm_receipt_writer`, `v29_cordis_executor`, `v29_migration_admin` —
`v29/cordis/schema_v1.sql:19-22`) and the `v29_cordis` schema; step 7 is the Cordis kernel that a
real executor consumes. It is **not** the whole chain: an edge on versions the step does not read
would make version 13 un-applicable on a minimal cluster and would couple it to G3's migration
schedule. The existing cross-schema dependency check remains the backstop — every version ≥ 3
requires `v29_cordis` to exist at apply time (`v29/migrations.py:1979-1983`).

The cross-schema dependency validator must also be extended for version 13 to check that
`v29_wasm_extension_owner`, `v29_wasm_executor` and `v29_cordis_executor` exist before the step
runs (the existing validator only checks `v29_cordis` and, for step 5, `v29_runtime` —
`v29/migrations.py:1979-1987`); a fresh cluster that skipped step 1 must fail closed with
`missing_dependency` rather than a raw `role does not exist`.

A separate `g5` registry profile requires the complete production chain plus 13
(`G4V2_REQUIRED_VERSIONS ∪ {13}` = `1..5,7..13`), declared the same way `g4v2` was: a new
`G5_REQUIRED_VERSIONS` constant, both profile dicts, the whitelist at `:839`, and a
`_check_profile_registration` branch requiring `{7,8,9,10,11,12,13}` and no version 6. Keeping the
profile separate means `g1`–`g4v2` keep their exact frozen version sets.

### S1 — Package skeleton + expected contract package + pin table

Exclusive set: `v29/wasm/__init__.py`, `v29/wasm/pgagent_wasm/__init__.py`,
`v29/wasm/pgagent_wasm/migrations.py`,
`v29/wasm/pgagent_wasm/sql/schema.sql` (creates the file and its single step-13 section; S2–S5
  extend that same section under sequential ownership, they do not create a second file),
`v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit`,
`.../contract.json`, `.../provenance.md`,
`v29/wasm/pgagent_wasm/expected_contract_manifest.json` (reviewed digest list),
`v29/tests/test_g5_expected_contract.py` (new).

The registrar module must expose `MIGRATION_STEPS` (a non-str iterable of declarations with
`version, step_name, schema_filename, domain, depends_on`) and have `__file__`; the schema file must
carry exactly one `-- v29-migration-step: 0013_wasm_admission` section with a single trailing
newline and no `BEGIN;`/`COMMIT;` (`v29/migrations.py:763-781`, `:582-611`).

The declaration must **repeat the catalog values exactly** — `version=14`,
`step_name="0014_wasm_admission"`, `schema_filename="sql/schema.sql"`, `domain="wasm"`,
`depends_on=(1, 7)`. See the execution deviation at the top of this plan: version 13 is the
G4R runtime successor, not this step. The loader re-normalises and compares every one of them against the catalog
entry and raises `MigrationConfigurationError` on any mismatch
(`v29/migrations.py:699-737`: unknown version, step-name mismatch, domain mismatch, depends_on
mismatch, unknown schema file). So the S0 catalog line and the S1 module are one edit contract
split across two stages: if S0's `depends_on` differs from what S1 writes, the whole registry fails
to load and `accept` goes red. The S1 gate must therefore load the registry first, before touching
any SQL.

Gate (`test_g5_expected_contract.py`):
- recomputes `expected_wit_source_digest` from `expected.wit` bytes and requires it to equal both
  `contract.json` and the pin row — the value this plan computed is the first expected constant:
  `88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc`;
- refuses a contract package whose `package/version/world` differs from the design §6.1 world, or
  which names a second package/world (`expected-wit-contract-v1.md:28-33`);
- refuses a manifest whose recorded file digest does not match the repo bytes;
- refuses a parser coordinate other than the singleton, in both `contract.json` and the manifest;
- `expected_surface_digest` is produced by the pinned resolver at gate time and compared to
  `contract.json`; if the resolver is unavailable the gate **fails closed** (it does not skip and
  does not print a pass) — matching the “tool absent ⇒ refuse, never degrade” rule from the reuse
  decision (`docs/designs/v29-g5-v26-reuse-decision-2026-12-21.md:279-284`).

### S2 — Admission schema and writer (layer B)

Exclusive set: the step-13 section of `v29/wasm/pgagent_wasm/sql/schema.sql`, the regenerated
`v29/wasm/pgagent_wasm/ddl_manifest.json` (S0 created it; each SQL change refreshes
`step_sha256` and the `functions[]` list), `v29/wasm/pgagent_wasm/admission.py` (pure Python
helpers: section scan, strict JSON, digest functions — importable without a DB so they are
unit-testable), and `v29/tests/test_g5_admission.py` (new, live).

Gate (`test_g5_admission.py`, live on disposable PG 18.4 via
`v29.migrations.ScratchCluster`, profile `g5`):
- the manifest gate first: step 13's observed `pgagent_wasm.*` function set equals the manifest
  `functions[]` and `step_sha256` matches the step bytes — the check that fails if the SQL drifted
  from its reviewed inventory;
- applies the chain `1..5, 7..13` (no 6) and asserts `pgagent_wasm` exists with exactly the three
  tables, owned by `v29_wasm_extension_owner`;
- positive: admit the known-good fixture component; row is `admitted`, `admission_id` is the
  recomputed uuid5, `artifact_digest` equals sha256 of the exact bytes, `section_digests` has
  exactly the four carrier keys;
- replay: same call twice ⇒ second is `replay`, row count stays 1, `admitted_at` unchanged;
- conflict: a caller-supplied `artifact_digest` that does not match the recomputed one ⇒
  `refused`, zero rows;
- negatives, one per carrier §7 class: missing declaration, duplicate `pgagent:component`,
  `noncanonical_encoding`, `noncanonical_array_order`, `unknown_field`, `duplicate_key`,
  `schema_version_unsupported`, `unsupported_profile`, `invalid_component_identity`,
  `binary_size_limit`, `declaration_size_limit`, `import_count_limit`, `export_count_limit`,
  `capability_count_limit`, `string_size_limit`, `capabilities_not_empty`, old `component-type`
  carrier ⇒ each writes exactly one rejection row with the matching `reason_code` and **no**
  `admission_id` anywhere;
- the rejection side: assert `surface_digest` is not a column of the rejection table at all, and
  that `artifact_admit` returns `committed` with the rejection disclosure only;
- append-only: `UPDATE`/`DELETE` on both tables raises (as owner and as `v29_loader_admin`);
- `UNIQUE` determinism key: insert the same key twice by direct SQL as owner ⇒ violation.

### S3 — Admission functions, ACL, and the role audit gate

Exclusive set: the function bodies within step 13, `v29/tests/test_g5_role_audit.py` (new, live).

Gate (`test_g5_role_audit.py`, patterned on `v29/tests/test_g3_sql_role_audit.py`): for each of
`v29_loader_admin`, `v29_wasm_executor`, `v29_runtime`, `v29_operator`, `v29_readonly` and a fresh
random login in that group:
- no table-level DML grant on any new table, for any of them;
- a real attempt to `INSERT`/`UPDATE`/`DELETE` each new table is refused;
- `artifact_admit` is EXECUTE-able by `v29_loader_admin` and refused for the other four;
- `expected_contract_register` is EXECUTE-able only by `v29_migration_admin`;
- every new function is `SECURITY DEFINER` with a fixed `search_path` (read the catalog, assert the
  attribute and the literal), matching the G0 `AM-SEARCHPATH-001` requirement;
- no `ROW LEVEL SECURITY` anywhere in `pgagent_wasm`;
- `has_table_privilege`-level assertion that the only grantee with SELECT on the tables is
  `v29_readonly` plus the API owners — so a future grant cannot silently appear without review.

### S4 — Approval schema, writer, and the second-authority gate

Exclusive set: the approval portion of step 13, `v29/wasm/pgagent_wasm/approval.py`,
`v29/tests/test_g5_approval.py` (new, live).

Gate (`test_g5_approval.py`):
- approve requires an admitted row: with an unknown `admission_id`, a rejection id, or a digest
  mismatch ⇒ `refused`, zero rows;
- approve happy path: one `active` row, all eight bound digests set, `wasm_artifact_approval_require`
  returns `approved`;
- replay: same approve twice ⇒ `replay`, one row;
- partial unique: a second `active` approval for the same `admission_id` is impossible; the gate
  proves it by an owner-level direct insert attempt;
- revoke: `require` flips to `denied` in the same transaction as the revoke; bound columns unchanged
  (asserted by comparing the non-state columns before/after); revoke twice ⇒ `replay`/`conflict`
  per the closed disposition;
- supersede: `active → superseded` with `superseded_by` pointing at the new approval; the new row
  required its own admitted row and a separate approve call;
- immutability: an owner-level `UPDATE` of `artifact_digest`/`surface_digest`/`admission_id` raises;
- the four "no second authority" assertions of §6.4 plus: the catalog has **no** other table with
  columns named `approval_id` or `approved_by` inside `pgagent_wasm`, and `operator_approvals`
  still has exactly its G1 columns (compare the column set against `v29/cordis/schema_v1.sql:114-133`);
- a new table in `v29_cordis` must not exist beyond the one approval table (assert the `v29_cordis`
  table set equals the frozen list plus exactly one new name) — this is the check that would catch a
  stray second approval or receipt table.

### S5 — Re-verification, invalidation, and negative matrix

Exclusive set: the `artifact_admission_verify` / `wasm_artifact_approval_require` bodies,
`v29/tests/test_g5_trust_chain_matrix.py` (new, live), and any fixtures under
`v29/wasm/pgagent_wasm/tests/fixtures/`.

Gate — the matrix (each row is an assertion, table form in the plan rather than prose so it stays
checkable):

| # | Case | Expected |
|---|---|---|
| T1 | admitted + approved, require with matching digests | `approved` |
| T2 | admitted + approved, require with one tampered byte | `denied` (artifact_digest mismatch), no write |
| T3 | admitted + revoked | `denied` |
| T4 | admitted + superseded, old id | `denied` |
| T5 | admitted, never approved | `denied` (`approval_absent`) |
| T6 | rejected admission, require | `denied` (`admission_absent`) |
| T7 | parser coordinate string mutated in the row by owner-level SQL | the CHECK constraint + recomputed context digest refuse; `require` `denied` |
| T8 | same bytes, two labels (the spike's J05–J08 relabel ambiguity) | two admission rows; approving one does not approve the other |
| T9 | fixture from S2 replayed under a second process (restart) | `replay`, identical id, identical digests |
| T10 | concurrent admit race (two connections, both orders) | one `committed`, one `replay`; one row |
| T11 | concurrent approve race | one `committed`, one `replay`; one active row |
| T12 | concurrent approve vs revoke | both orders, no lost update, no second active row |
| T13 | `admission_context_digest` recomputation from wrong profile fields | refused at insert / by CHECK |
| T14 | approval for a `canonical`-but-wrong expected contract id | `refused` (`expected_contract_absent`) |

### S6 — Migration/registry integration, cleanup proofs, closeout

Exclusive set: `v29/tests/test_g5_registry.py` (final form), `docs/reviews/v29-g5-admission-conformance-matrix.md`,
`docs/reviews/v29-g5-admission-deviation-ledger.md`, `v29/README.md` (G5 section),

Plumbing this stage needs (added in S0, which owns `v29/migrations.py`): `accept()` and `main()`
today recognise only `g1`, `g1-r` and `g2` (`v29/migrations.py:6777-6790`, `:6966-6975`), so the
`g5` profile needs an entry there — either a dedicated `_accept_g5_registry()` in the shape of
`_accept_g2_registry` (`:6654`) or, if that would couple acceptance to G5 vectors, a plain
`accept --profile g5` that applies the profile, prints the applied chain and proves cleanup without
claiming vector execution. The second option is recommended so S6 does not depend on the executor.

Gate:
- `accept --profile g5` applies `1..5,7..13` on a clean scratch cluster, prints a stable line
  (shape below), and proves cleanup;
- a second full run on a fresh cluster reproduces the same digests and the same row ids;
- ledger negative matrix: version 14 is unknown, version 6 is `deferred_unregistered`, partial
  marker refused — with the probe numbers moved in S0;
- `test_g3_registry_catalog.py` (or a G5 successor) proves no registered version is used as an
  unknown probe;
- the G5 conformance matrix and deviation ledger exist and record the two maintenance items S0
  must log (the `v29/wasm` directory predicate and the probe bump).

Suggested terminal line for the new gate, in the repo's existing style:

```text
[passed] v29 g5 admission trust chain; cases=<N>; live=true
```

## 9. Gate and command list (what proves this plan)

```bash
# S0 registry maintenance must not break frozen profiles
uv run --frozen python -m v29.migrations accept
uv run --frozen python -m v29.migrations accept --profile g2
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g3_registry_catalog.py
uv run --frozen python v29/tests/test_g2_registry.py
uv run --frozen python v29/tests/test_g3_registry.py
uv run --frozen python v29/tests/test_settlement_projection.py

# S1..S6 new gates
uv run --frozen python v29/tests/test_g5_expected_contract.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_admission.py --live
uv run --frozen python v29/tests/test_g5_role_audit.py --live
uv run --frozen python v29/tests/test_g5_approval.py --live
uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live

# existing protective regression
uv run --frozen python tools/check_g3_regression.py --full
```

Naming and `live` flags follow the existing convention (`test_g3_registry.py`,
`test_agent_loop.py --live`). Every gate must exit 0 on a clean checkout with no network and no
provider credentials; the frozen carrier validator
(`python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py`) must still print its pass line,
and the G0 validator must still pass, because this plan touches neither.

**Two clean reproduction runs** are required for the closeout, as G3/G4 did: run each new gate twice
on a fresh scratch cluster and require identical digests/ids/counts; record both run ids in the
conformance matrix; keep the private evidence directory `0700`/`0600` and ignored by Git; publish
only statuses, counts and digests.

## 10. Risks, rollback, and what must not be claimed early

### 10.1 Risks

| Risk | Effect | Mitigation in this plan |
|---|---|---|
| Layer-B SQL re-verification diverges from the spike oracle | an admission accepted that the carrier would reject, or vice versa | S2's negative matrix is one row per carrier §7 class; the spike's `pgagent_component.rs` is the behavioural reference, and the fixtures are copied from the spike corpus (not the code) |
| Parser coordinate hard-coded in two places (SQL CHECK + contract pin) drifts | admission accepted under a stale coordinate | `artifact_admission_rules()` returns the constants from one place; the gate asserts the CHECK literal equals the returned value |
| The `v29/wasm` absence predicate removal hides a real G1 regression | G1 profile could accidentally load a later step | S0 replaces the file predicate with the semantic profile assertion (already the D-G4-02 precedent) and runs `accept` + the G2 registry gate |
| A new version 13 breaks the unknown-probe invariant | `test_g3_registry_catalog.py` red | probe bump is part of S0, the gate is run before any wasm file exists |
| Approval acquires policy semantics by accident | second authority, and a decision nobody took | schema has no policy columns; O-8 recorded as out of scope; a gate asserts the column set |
| The plan's advisory-lock keys collide with an existing key | serialization fault | pick fresh namespaced keys; the keys in `v29/migrations.py` (`829051001`), G3 (`829051002`), Cordis G lock `(24,1)` are documented and must not be reused |
| A wasm-namespace function is invisible to the existing guarded scanner (`v29/migrations.py:5122` matches only `v29_\w+.\w+`) | an unreviewed function slips into step 13 | S0 adds a `pgagent_wasm`-namespace scanner and a manifest gate (S2) that compares the observed set to `functions[]` and the step bytes to `step_sha256`; a gate run proves the empty-set case is rejected too |
| Rust/pgrx toolchain unavailable when S1..S5 run | gates fail to produce `expected_surface_digest` | gates fail closed with an explicit `toolchain_missing`, never skip; only the surface digest needs it, all other gates are pure SQL/Python |
| Scope creep into the G5 executor | this plan's gates get entangled with execution vectors | §11 entry conditions: nothing in this plan claims execution; the executor has its own plan |

### 10.2 Rollback

- Each stage is a separate commit; rollback is `git revert` of that commit. No force-push.
- A version-13 migration that has been applied to a scratch cluster is discarded with the cluster;
  for any persistent database the rule is the migration contract's: rollback only via a new
  migration, never by deleting published authority data
  (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:951`). Since no admission row is
  derivable from anything else, a rejected reverse migration cannot silently “fix” history.
- Reverting S0 alone is safe before S1 lands; after S1, reverting S0 leaves `v29/wasm/**` on disk
  and the G1 static check will fail, which is the correct fail-closed outcome and must not be
  worked around by deleting the check again.
- Existing frozen bytes (G0 carrier, G1 constants, G2/G3/G4 SQL and manifests) are never touched
  by any stage, so their rollback never arises.

### 10.3 Explicit non-claims of this plan

1. No G5 gate or G5 executor capability is claimed; no guest can be executed as a result.
2. No cross-parser-version stability; the singleton coordinate stands.
3. No author or provenance proof — old/new ABI relabel remains distinguishable only by label.
4. `binding_sufficient_for_admission` is [resolver output]; a layer-B-only admission does not prove
   the resolved surface. The plan says so in §D5 and the gate refuses a non-singleton resolver.
5. No capability vocabulary, no `policy_digest`, no grant lifecycle.
6. No claim that the 2026-12-25 spike evidence is a production gate: the spikes remain GO at
   candidate level and production admission was `INCONCLUSIVE / 不得启用`
   (`docs/reviews/v29-g5-spikes-summary.md:154`). This plan does not change that sentence; it
   defines the work that would.

## 11. Entry conditions for the remaining G5 work (not included here)

### 11.1 G5 production executor — entry conditions

The executor plan may start only when:

1. this plan's S0–S6 are delivered and two clean runs agree;
2. the pinned resolver binary digest is fixed and its `wasmparser`/`wit-parser` coordinate equals
   the singleton;
3. the executor architecture question is decided (§11.3);
4. the CBOR profile is frozen wherever the executor's receipts need it — `v29-cbor-profile-v1` is
   still a candidate (`docs/reviews/v29-g5-spike-cbor-golden-report.md:8`), and G0 has no such file
   (`docs/designs/v29-g0/` has no cbor profile), so no receipt digest may depend on it yet.

### 11.2 What the executor must not inherit from this plan

- it must not accept a caller-supplied `step_execution_id` or `attempt` (the v26 mistake recorded at
  `docs/designs/v29-g5-v26-reuse-decision-2026-12-21.md:316`);
- it must not reuse `w2_known_reuse_control`'s shared Store/Instance;
- it must not read `pgagent_wasm` catalog rows as its own approval authority — it calls
  `wasm_artifact_approval_require`;
- it must not add a receipt table in this plan's schema; step receipts are the executor's own
  additive version.

### 11.3 Open architecture decision (deferred, not prejudged)

pgrx in-backend extension versus Python-loaded Rust cdylib is unresolved
(`docs/designs/v29-g5-v26-reuse-decision-2026-12-21.md:191-227`, recommendation Option A). **This
plan deliberately does not depend on it:** S0–S6 need no Rust at all except the resolver used to
extract `expected_surface_digest` and `section_digests`, which is a host-side tool. A separate
architecture spike should be scheduled before the executor plan, not inside this one, so the
decision does not block admission.

### 11.4 v26 reuse disposition for this plan's surface

Per the reuse decision's ledger (`docs/designs/v29-g5-v26-reuse-decision-2026-12-21.md:52-182`)
and the consult/port/retire verdicts: **consult** the v26 schema and trust-chain references
(`v26/contracts/schema/0001_pgagent_wasm_catalog.sql`, `v26/w2/pgrx/src/lib.rs`'s six-check chain),
**port** nothing here (the port rows target the executor/ABI/runtime files, not admission or
approval), **retire** the old ABI lock and spike vendor plumbing. The 0006 candidate is
**consult only** — it is not executed, not edited, and its `artifact_approval` object is not
created.

## 12. Decisions and defaults (what a reviewer should confirm)

The plan recommends a default for each; each is a genuine technical choice with a defensible
alternative, not a permission gate.

| # | Question | Recommended default | Alternative | Why the default |
|---|---|---|---|---|
| O-1 | Copy-on-write a new 0006 vs amend in place | **neither: never materialize 0006's objects.** Step 13 creates a fresh schema object that omits `artifact_approval`; 0006 stays an unexecuted candidate | copy-on-write a new `0007_wasm` candidate file; in-place edit of 0006 bytes | in-place would break the G0 freeze digest (`v29-g0-reference-freeze.md:54`) and copy-on-write still gets nothing executable; skipping 0006 avoids both while honoring version 6 = deferred |
| O-2 | Version number for G5 | **14** (13 was free at planning time; G4R took 13 before S0, so the same rule moves G5 to the next free number) | 10 (strategy intent); reuse 6; reuse 13 | 10–13 are taken; 6 is frozen deferred. Unknown probe is 15 |
| O-3 | Where the approval table lives | **`v29_cordis`** | `pgagent_wasm` (0006 candidate) | authority matrix §2 puts approval in `v29_cordis`; keeps one approval schema |
| O-4 | Where the expected WIT contract lives | **repository package under `v29/wasm/pgagent_wasm/contracts/`** with a DB pin table | all in DB; G0 freeze now | DB would be self-proving; G0 freeze now would change a pinned index |
| O-5 | Does admission verify in SQL or only on host | **split by capability (D5)**, layer B in SQL | host-only | host-only makes the fact an assertion with only one independent digest |
| O-6 | Rejection rows in the same table or separate | **separate `artifact_admission_rejections`** | same table with nullable digests | profile §4 forbids consuming a rejected digest; absence of columns is the strongest form of that rule |
| O-7 | `admission_verifications` audit table | **defer to executor stage** | add now | keeps the write surface minimal; `verify` is read-only |
| O-8 | Is a `policy_digest` / capability policy part of approval | **no, out of scope** | add `wasm_capability_policies` now (P5 draft) | no policy vocabulary is frozen; approval must not acquire policy semantics |
| O-9 | Approval expiry | **none in this plan** | bind expiry from the start | no expiry vocabulary exists; revocation covers the immediate need |
| O-10 | `admitted_by` / `approved_by` semantics | **`session_user` captured at write** | parameter-supplied actor | repo rule: SQL derives identity from the login, not from a wire field |

## 13. Open questions (surviving, genuinely unresolved)

1. **Which resolver, at which digest?** The plan pins a coordinate string, not a binary. A gate needs
   a pinned resolver artifact digest to make `resolver_digest` meaningful; whether that is a
   vendored binary, a wheel, or a build step is an executor-adjacent decision.
2. **Should the expected contract package also be registered in a G0 freeze?** The plan does not do
   it; if a reviewer wants a frozen expected contract, that is a new scoped freeze index (the
   existing one expects exactly four rows, `validate_pgagent_component_freeze.py:27`).
3. **What happens to an approval when a new profile version appears?** The plan says old rows stay
   valid in their own context (profile R10). Whether an executor should treat “no approval in the
   *current* context” as denial is the executor's call; this plan's `require` only answers for the
   current singleton, which makes that behaviour explicit.
4. **Does the executor need an approval-to-run correlation?** The plan records none (no `run_id`
   on the approval), because approvals are catalog facts. If run-scoped approvals turn out to be
   needed, that is an additive column on a *new* table, not a rewrite of this one.

## 14. References

- Declaration carrier (frozen, scope-limited 2026-12-26): `docs/designs/v29-g5-pgagent-component-declaration-v1.md`
- Profile: `docs/designs/v29-g0/pgagent-component/profile-v29-wasm-admission-profile-v1.md`
- Limits: `docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md`
- Expected WIT contract: `docs/designs/v29-g0/pgagent-component/expected-wit-contract-v1.md`
- Scoped freeze index: `docs/reviews/v29-g0-pgagent-component-declaration-freeze.md`
- Spike evidence: `docs/reviews/v29-g5-spikes-summary.md`, `v29-g5-spike-dig-section-report.md`,
  `v29-g5-spike-dig-surface-report.md`, `v29-g5-spike-w1-abi-report.md`,
  `v29-g5-spike-cbor-golden-report.md`
- v26 reuse decision and port ledger: `docs/designs/v29-g5-v26-reuse-decision-2026-12-21.md`
- Admission draft: `docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md`
- Capability policy draft: `docs/plans/v29-capability-policy-v1-draft-2026-12-15.md`
- Core tightening draft: `docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md`
- Design: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §4.3, §5.2, §6.1–§6.4, §10, §11, §13
- Authority matrix: `docs/designs/v29-authority-matrix.md`
- 0006 candidate: `docs/designs/v29-g0/sql/0006_wasm.sql`
- Migration registry: `v29/migrations.py`; probe gates: `v29/tests/test_g3_registry_catalog.py`
- G3 authority: `v29/exec/schema_v1.sql`, `v29/exec/schema_v3_base.sql`, `v29/exec/schema_v3.sql`
- G4 authority: `v29/runtime/schema_v1.sql`, `v29/cordis/schema_v1.sql`
