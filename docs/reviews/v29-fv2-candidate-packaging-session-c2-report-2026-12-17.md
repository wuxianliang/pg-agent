# V29 foundation-v2 candidate packaging — Session C-2 WI3 report

Date: 2026-12-17  
Scope: Session C-2 work item WI3 only — evidence-index regeneration, gap reconciliation, and final reporting. WI1 and WI2 were inputs and were not redone.

`credit_emitted:false` is literal and controlling throughout this report. Nothing here is owner signoff, gate pass, foundation-v2 credit, G2+ credit, migration authorization, production approval, or final-candidate migration mechanism revalidation.

## 1. Result summary

Created a new candidate evidence-index revision without overwriting the C-1 skeleton:

- `v29/validation/candidate/recomputable-evidence-index.c2-r1.json`
- raw file sha256: `a8eadae9edadbe960a5789e4c55fd346b9238ecb6e7e44e188144874d40bc75e`
- canonical domain-separated `index_digest`: `16bd657e4a80b12bd1a0f5d82fac81179817a05bd2ec425289d3709a88f47e2c`
- file mode observed after write: `0600`
- artifact bindings: 45 total — 40 file, 2 delimited-section, 1 embedded-step, 2 external-evidence identities
- evidence entries: 19
- validator state summary: `missing:4`, `not_attempted:1`, `stale:1`, `unrecomputable:3`

The state summary counts explicit states across artifact bindings and evidence entries; it is not a count of unique physical files.

The C-2 candidate package validates offline as a package:

- manifest valid: true
- acceptance package valid: true, with aggregate still `not_proven`
- evidence index valid: true
- digest-direction errors: 0
- digest graph observed in the offline package validation: 3 nodes; edges from manifest digest `7036e82171c9a4934136b68b194aa51e6e5e8313d77f30dbbe377bb2d8593fe7` to index digest `16bd657e4a80b12bd1a0f5d82fac81179817a05bd2ec425289d3709a88f47e2c`, and from acceptance digest `a58d02127e8616a053e20d59b77c0306be2272bbd79cc9b3925e8dbd8552b895` to the same index digest
- `credit_emitted:false`

Acceptance remains `not_proven` with 4 blocking unresolved items, `closed_non_file_entries=2`, `missing_current_regression_entries=0`, and `non_file_entries=2`. The improvement since C-1 is real but limited: required packaging/validator non-file closure and ordinary regression packaging are now represented; the final-candidate blockers remain open.

## 2. Fixed input-binding facts used by WI3

These values were recomputed during WI3 assembly and matched the WI2 binding exactly:

| identity | digest |
|---|---|
| scoped worktree digest | `054d556512de6ab7f0de984b5d78fa0243d1034d332c1119e97f4d2b720d8bf4` |
| input-bundle digest | `2fde07a710266cb063c2fc302ace1457d894018b421feb15d8e8e41e2d7a282d` |
| validator implementation subset digest | `d667bbb08226985c50cd833dc9116929e04efc90f496ebcb22de1b20f16298ba` |
| input-bundle rule id | `fv2-input-bundle-c2-r1` |
| scope id | `fv2-candidate-worktree-scope-c2-r1` |

Rule/inventory inputs:

| artifact | sha256 |
|---|---|
| `docs/designs/v29-g0/foundation-v2-input-bundle-digest-rules-2026-12-17.md` | `34d59efd0d09b68a9116266ac5bea216dcf48b7e8ffe5d8e6ced67509967fcca` |
| `v29/validation/candidate/c2-input-inventory.r1.json` | `152e4d4c87c25a5e14923bf289a425b1263152f0608606eaf179673c3452d3c4` |
| `v29/validation/candidate/c2-runner-interface-inventory.r1.json` | `862e1efba231b396f78a2b4445510c369de762eed0545b0d2ad3e5e7f152ae3a` |

Subject identities are deliberately distinct:

- Candidate manifest/evidence-index subject source identity: commit `93f1a9872946f7023ee004de6464989467131b4a`, tree `8748c7b84fd91ecf73fc535b5c8e2d3cf1e148fe`.
- Acceptance package `g1r_input` historical input identity: commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60`, tree `a6cdb3df799100fb3a40fd1cdfe3db259667c277`.

These are not interchangeable and were not mixed.

## 3. Artifact inventory and digests

### 3.1 WI2 input artifacts integrated by WI3

| artifact | raw file sha256 | canonical/result digest where applicable |
|---|---|---|
| `v29/validation/candidate/c2-input-bundle.c2-r1.json` | `0c786d4d184e0eef5b6fbf20f9308a21129194e13d1b6ac4f8ab02fe18d2b9d6` | input-bundle digest `2fde07a710266cb063c2fc302ace1457d894018b421feb15d8e8e41e2d7a282d` |
| `v29/validation/candidate/c2-packaging-manifest.c2-r1.json` | `54b761fc18770a33a19129fcbbebb209e33f50784c02b26828da7e02f9b05c1a` | not a self-digest artifact; non-evidence packaging manifest |
| `v29/validation/candidate/c2-packaging-negative-matrix.c2-r1.json` | `42d9ee729d746273f3626fcbf2f87cb6e8108d35f2ea8c07169a534c58700906` | `4f284acc457a045cc35919ac76ddb1c39f7984dc2e8dea28b090cd0da86e446f` |
| `v29/validation/candidate/foundation-v2-candidate-manifest.c2-r1.json` | `40f9cf8942844804396d57fc5d583828750f03e893ba5e3197db629ede1be03b` | `7036e82171c9a4934136b68b194aa51e6e5e8313d77f30dbbe377bb2d8593fe7` |
| `v29/validation/candidate/g1r-mechanism-acceptance-input.c2-r1.json` | `d1c96d7d2ef27793332a8b82f7ca6ccdad13fbe39336d2ab1c124921dca45c36` | `a58d02127e8616a053e20d59b77c0306be2272bbd79cc9b3925e8dbd8552b895` |

### 3.2 WI3 output artifact

| artifact | raw file sha256 | canonical self digest |
|---|---|---|
| `v29/validation/candidate/recomputable-evidence-index.c2-r1.json` | `a8eadae9edadbe960a5789e4c55fd346b9238ecb6e7e44e188144874d40bc75e` | `16bd657e4a80b12bd1a0f5d82fac81179817a05bd2ec425289d3709a88f47e2c` |

### 3.3 Machine-packaged ordinary regression evidence

These are ordinary current regression evidence only. Even though `test_contracts.py` includes ordinary migration acceptance checks, none of these rows is B2/MIG-DRYRUN retry evidence or final-candidate migration mechanism revalidation.

| runner | evidence file raw sha256 | exact command | exit | canonical result digest |
|---|---|---|---|---|
| `contracts-plus-ordinary-migration-acceptance` | `3c1a8195f092a19dd18d61915a42f972e3b61466ef074edff6704d15811056db` | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_contracts.py` | 0 | `b1a462163d95e95395e5e7cb1a0286731c36ba5964acf8cdd02fff1ddc4acd32` |
| `g1-vector-runner` | `393c1ce6ee7417340e7de91b5a394634f0a7c760870e72411381403ecfb8a5dc` | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_g1_vector_runner.py` | 0 | `01ff69d8366c6186080ce54475a5c41ed2483042cc94f7fd00c952553207ff5a` |
| `session-g1-default` | `98ed3cef8aba1c8eacde340894070601d00e97e0808a5f0cb391527caea5e3f9` | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py` | 0 | `9c78cae3b862734308bce79ccfe311a9a8ba61fc282cab337014134a73c42dd9` |
| `session-g1-r-structural` | `7dae5d75779871953f92448802053bfdcc05dff9b026ddbaf31abe7ea2285076` | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py --profile g1-r` | 0 | `19e5333a92ddec66cb9d43eeff43fde800474c1df09affa66bc10d03a7bcc5b8` |

Evidence file paths are respectively:

- `v29/validation/candidate/c2-regression-evidence-contracts-plus-ordinary-migration-acceptance.c2-r1.json`
- `v29/validation/candidate/c2-regression-evidence-g1-vector-runner.c2-r1.json`
- `v29/validation/candidate/c2-regression-evidence-session-g1-default.c2-r1.json`
- `v29/validation/candidate/c2-regression-evidence-session-g1-r-structural.c2-r1.json`

### 3.4 WI3 machine-packaged static-validation input evidence

These files were generated once before the evidence index so the index could bind them. They are input evidence to WI3 packaging, not proof of final acceptance.

| runner | evidence file raw sha256 | exact command | exit | canonical result digest |
|---|---|---|---|---|
| `fv2-validation-regression` | `6270abd43c13d8fd4bcefebfc42c20126349e314e9c027cf918829cc5f976796` | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_fv2_validation.py` | 0 | `7406ef12b483804d2a34bdbd7f42351490ab2bdcd9f0c8776e55a04f0872883f` |
| `fv2-validate-candidates` | `b2c8d4f70224f9dd229b6c7b7182d1a26d8876a49ea32d5c40746a7cdab7c995` | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator validate-candidates` | 0 | `b1d0636449fc22fde7c4548ac848bb1617c610a834641742c2d3f9a64230e817` |
| `fv2-check-non-file-keys` | `a134f347627f8e07694896112a8aa79687c083ec4ff37da4baf8792ce46838e9` | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator check-non-file-keys` | 0 | `a60e2eee623cf744a0672abc8c39fddf3d4592782f4958ca0dd2f8cdcf3397d4` |

Evidence file paths are respectively:

- `v29/validation/candidate/c2-static-validation-evidence-fv2-validation-regression.c2-r1.json`
- `v29/validation/candidate/c2-static-validation-evidence-fv2-validate-candidates.c2-r1.json`
- `v29/validation/candidate/c2-static-validation-evidence-fv2-check-non-file-keys.c2-r1.json`

Observed static-validation facts:

- `test_fv2_validation.py`: `[passed] v29 fv2 offline validation checks; cases=528; vectors_pass=0`
- `validate-candidates`: valid true for the three C-1 skeletons as skeletons; skeleton acceptance aggregate still `not_proven`, `closed_non_file_entries=0`, `missing_current_regression_entries=2`
- `check-non-file-keys`: all three locally defined non-file keys recomputed successfully

The machine evidence files use evidence ids beginning `c2-regression-...` even when `evidence_class` is `static_validation`. That is a naming/provenance limitation of the shared execution-evidence helper, not a claim that static validation is ordinary regression evidence.

## 4. Commands actually run in WI3

### 4.1 Static-validation evidence generation

The exact recovered one-off command text is preserved in `prompt-exports/session-c2-wi3-static-evidence-generation-command.txt`; exact command-text sha256 `6528cca1cdf178475d85cf84f6d1884960d866384b90da20e4ef165a4296805e`. It exited 0 and wrote the three static-validation evidence files listed above. The exact command was:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python - <<'PY'
import json
from pathlib import Path
from v29.validation.fv2_core import (
    C2_SCOPE_ID,
    C2_INPUT_BUNDLE_RULE_ID,
    PackagingInputError,
    assemble_c2_input_bundle,
    assess_execution_evidence,
    execute_authoritative_runner,
    load_c2_runner_inventory,
    verify_c2_input_bundle_unchanged,
    write_json_oxcl,
)

root = Path.cwd().resolve()
runner_ids = (
    "fv2-validation-regression",
    "fv2-validate-candidates",
    "fv2-check-non-file-keys",
)
outputs = {
    runner_id: "v29/validation/candidate/c2-static-validation-evidence-" + runner_id + ".c2-r1.json"
    for runner_id in runner_ids
}
for relative in outputs.values():
    if (root / relative).exists() or (root / relative).is_symlink():
        raise SystemExit("refusing to overwrite existing output: " + relative)
assembly = assemble_c2_input_bundle(root)
inventory, inventory_sha256 = load_c2_runner_inventory(root)
runners = {row["runner_id"]: row for row in inventory["runners"]}
missing = [runner_id for runner_id in runner_ids if runner_id not in runners]
if missing:
    raise SystemExit("runner inventory missing required rows: " + ",".join(missing))
written = {}
summaries = {}
created = []
try:
    for runner_id in runner_ids:
        evidence = execute_authoritative_runner(root, runners[runner_id], assembly, runner_inventory_sha256=inventory_sha256)
        result = evidence["canonical_result"]
        failures = assess_execution_evidence(
            evidence,
            expected_worktree_digest=assembly["scoped_worktree"]["digest"],
            expected_input_bundle_digest=assembly["input_bundle"]["digest"],
        )
        if failures:
            raise SystemExit("execution evidence invalid for " + runner_id + ": " + json.dumps(failures, sort_keys=True))
        if result["exit_code"] != 0:
            raise SystemExit("static validation runner exited nonzero: " + runner_id)
        relative = outputs[runner_id]
        written[relative] = write_json_oxcl(root / relative, evidence)
        created.append(root / relative)
        summaries[runner_id] = {
            "exit_code": result["exit_code"],
            "canonical_result_digest": evidence["canonical_result_digest"]["value"],
            "stdout_sha256": result["stdout"]["sha256"],
            "stderr_sha256": result["stderr"]["sha256"],
            "stdout_text": result["stdout"]["text"] if result["stdout"]["text_status"] == "embedded_utf8" else None,
        }
    verify_c2_input_bundle_unchanged(root, assembly)
except Exception:
    for path in reversed(created):
        try:
            path.unlink()
        except OSError:
            pass
    raise
print(json.dumps({
    "valid": True,
    "credit_emitted": False,
    "worktree_digest": assembly["scoped_worktree"]["digest"],
    "input_bundle_digest": assembly["input_bundle"]["digest"],
    "scope_id": C2_SCOPE_ID,
    "input_bundle_rule_id": C2_INPUT_BUNDLE_RULE_ID,
    "written_file_sha256": written,
    "summaries": summaries,
}, sort_keys=True, separators=(",", ":")))
PY
```

### 4.2 Evidence-index assembly

Mechanical one-off assembly script:

- path: `prompt-exports/session-c2-wi3-build-evidence-index.py`
- final script sha256: `baf872e93ed9d4d11c6cd367f81b73b211a149a2272ba3f2b9bdbe95740ef4b4`
- the script is orchestration-only and excluded from the scoped-worktree input digest

Commands:

1. `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python prompt-exports/session-c2-wi3-build-evidence-index.py` — initial exit 1 before any candidate artifact write, because the script's import path resolved to `prompt-exports` rather than the repository root (`ModuleNotFoundError: No module named 'v29'`). No evidence-index output was created.
2. The launcher in `prompt-exports` was corrected to insert the repository root into `sys.path`; no scoped input was edited.
3. `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python prompt-exports/session-c2-wi3-build-evidence-index.py` — exit 0. Before writing, the script recomputed the scoped worktree/input-bundle/validator digests, recomputed canonical self digests, assessed all execution evidence, validated the index in memory against the local schema registry, validated the three-artifact digest-direction set in memory, and verified the input bundle unchanged. It then wrote the index with `O_EXCL` semantics.

Observed successful assembly output:

```json
{"artifact_bindings":45,"credit_emitted":false,"evidence_entries":19,"index_digest":"16bd657e4a80b12bd1a0f5d82fac81179817a05bd2ec425289d3709a88f47e2c","input_bundle_digest":"2fde07a710266cb063c2fc302ace1457d894018b421feb15d8e8e41e2d7a282d","path":"v29/validation/candidate/recomputable-evidence-index.c2-r1.json","raw_file_sha256":"a8eadae9edadbe960a5789e4c55fd346b9238ecb6e7e44e188144874d40bc75e","state_counts":{"missing":4,"not_attempted":1,"stale":1,"unrecomputable":3},"valid":true,"validator_implementation_digest":"d667bbb08226985c50cd833dc9116929e04efc90f496ebcb22de1b20f16298ba","worktree_digest":"054d556512de6ab7f0de984b5d78fa0243d1034d332c1119e97f4d2b720d8bf4"}
```

### 4.3 Required authoritative post-index validation commands

All four commands exited 0. Stderr consisted of uv environment/deprecation synchronization noise, not validation failure output; stdout digests below are the authoritative captured result bytes.

| command | exit | stdout sha256 / bytes | stderr sha256 / bytes | observed result |
|---|---:|---|---|---|
| `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_fv2_validation.py` | 0 | `b09858e0f4a5ad8bbda6714655c5b8e187306ada44d1206c2cf2fcc6421bba48` / 70 | `98a9835e5597db2705a240a85060e193ac7d57bc088746d8383d1d6526659da2` / 312 | `[passed] v29 fv2 offline validation checks; cases=528; vectors_pass=0` |
| `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator validate-candidates` | 0 | `a6c3797fb29680ad48b5e25962b888e711425b6889932152f504f980b97d1ba8` / 2289 | `09e44e15d685a5eda22b0af330c72c8d1250519b169c972a3b4a3b82c02774b1` / 312 | valid true; schema family valid; direction errors 0; validates only the three C-1 skeleton paths |
| `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator check-non-file-keys` | 0 | `026bdc721ac9da7414d19a7a55a8ccbbb39431a80c4d40a215352e91224e43d2` / 878 | `eca0bc610fdf8f05d4ec28cc7774ddbbc39ba92e5cdcd20d7012abe82f9630f7` / 312 | valid true; all 3 non-file keys ok |
| `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator validate v29/validation/candidate/foundation-v2-candidate-manifest.c2-r1.json v29/validation/candidate/g1r-mechanism-acceptance-input.c2-r1.json v29/validation/candidate/recomputable-evidence-index.c2-r1.json` | 0 | `879e5df53cba7c356ae33ad2f38b51716606af6fcdf6fcb6416e51593391e3e9` / 6436 | `eca0bc610fdf8f05d4ec28cc7774ddbbc39ba92e5cdcd20d7012abe82f9630f7` / 312 | valid true; direction errors 0; all three c2-r1 artifacts valid; `credit_emitted:false` |

Non-file key results from the authoritative run:

| key | digest | ok |
|---|---|---|
| `v29/migrations.py#0005_runtime_projection` | `b66f29b80fe7c7615abcc518c9efc1dedcc5e324a135322fd5430cd9711e1440` | true |
| `docs/reviews/v29-g1-conformance.md#section10-schema-text` | `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246` | true |
| `docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md#canonical-section` | `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460` | true |

Important distinction: `validate-candidates` validates only the three C-1 skeleton paths and remains skeleton validation. The fourth command is the direct validation of the new c2-r1 manifest, acceptance package, and evidence index.

## 5. Evidence-index content and explicit limitations

The c2-r1 evidence index contains 19 evidence entries:

- 4 ordinary current regression entries
- 3 static-validation entries
- candidate/input identity entries for the scoped worktree/input bundle, candidate package identities, acceptance aggregate, negative matrix, and non-file-key closure
- retry-1 mechanism evidence with explicit unrecomputability limitations
- historical G1-R v3 acceptance as historical-only / credit-none evidence
- explicit absent/unattempted entries for final-candidate migration mechanism revalidation, foundation-v2 vector partition, accepted-deviation set, full scope-matrix regression package, and historical lineage representation

Explicit states preserved rather than hidden:

1. `v29/README.md` is `stale` relative to the old C0 input digest:
   - current sha256 `61060169a8c54105333ff1206591f54ceece08af2d8a065de3aeef9bb8be10b2`
   - old C0/input digest `2c6c5b32c76f4712ee2b2a81c0ee2593a36790a87c2bef1c7ddb87cf507853df`
2. Retry-1 public report file digest is current/recomputable as a file: `18fa33de43e4dc6cb60b2c72642216d6ec182ab9096a387b2ebdf051583bcf1c`.
3. Retry-1 raw evidence digest `7d9ed7a9f102b10ac7dc681b2923cb93cc831435e33f295f3c986715b164a0e9` is fixed externally but `unrecomputable` because private bytes are not packaged or copied.
4. Retry-1 harness digest `19ea5079780854a622a8d5cb49997368b6b89b8af822284e3b943319dab7bf4a` is fixed externally but `unrecomputable` because harness bytes are not in the tree.
5. Historical G1-R receipt `6c5b78b15c24c5bd566f4a7e4753e8a772fd7d13b95ce5de5daa1d10d25e5ee1` and coverage `9d0f7ebe7129dac62370f6cce62daa5d519487cefd629ee1d4cb1d7d701d09c0` remain external fixed identities with historical-only/credit-none treatment.
6. Final-candidate migration mechanism revalidation is explicit `not_attempted` / `not_run` in C-2.
7. Foundation-v2 vector partition, accepted-deviation set, full scope-matrix regression package, and historical lineage representation are explicit `missing` entries.

## 6. Negative-matrix closure

`v29/validation/candidate/c2-packaging-negative-matrix.c2-r1.json` is bound to the same scoped worktree and input-bundle digests. Its canonical result digest is `4f284acc457a045cc35919ac76ddb1c39f7984dc2e8dea28b090cd0da86e446f`.

Observed matrix facts:

- 32 cases total
- all 32 cases `ok:true`
- migration mechanism negative state remains `not_proven_final_candidate_revalidation_required`
- non-file closure is true for both baseline-required keys:
  - `v29/migrations.py#0005_runtime_projection`
  - `docs/reviews/v29-g1-conformance.md#section10-schema-text`

The matrix covers scoped ordering/mutation/missing/excluded/path/symlink failures, input-bundle ordering/missing/duplicate/placeholder failures, validator placeholder and digest-swap failures, embedded-step missing/replaced/mismatch/substitution/malformed-digest failures, section10 marker/body/digest/whole-file/key-as-file failures, unknown/duplicate non-file keys, wrong candidate input binding, nonzero exit represented as success, and historical evidence relabeled as current.

This is packaging/validator negative closure only. It does not close migration mechanism negatives requiring final-candidate revalidation.

## 7. Protected-file and input-freeze verification

Protected C-1 skeletons remained byte-identical:

| protected file | sha256 | match |
|---|---|---|
| `v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json` | `966a6e3af95133662cc266da2e05a8c73ff6836a4ab1057383f538dfdf36e14f` | true |
| `v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json` | `590ecffcc32694d1c1d71dfc03b5f829851f31f35b46fd3fc77ff1af0c92e5f7` | true |
| `v29/validation/candidate/recomputable-evidence-index.skeleton.json` | `0d2c131f81eb304cc002fb7c97838e47aed995a8204f337dc5a6b911a33382d9` | true |

Additional protected-input checks:

| file | sha256 | match |
|---|---|---|
| `uv.lock` | `12659559e6c275ee642be9fb93585556537a5529b2cbf68850db99a48ec942e9` | true |
| `docs/reviews/v29-fv2-candidate-prep-session-c1-report-2026-12-16.md` | `b643185c030606cd48a218603d4783a9c1508d81b0a45a25505e6fa80ae5c994` | true |

After index generation and the authoritative validation commands, the scoped input assembly was recomputed again:

- scoped entries recomputed: 80
- scoped worktree digest still `054d556512de6ab7f0de984b5d78fa0243d1034d332c1119e97f4d2b720d8bf4`
- input-bundle digest still `2fde07a710266cb063c2fc302ace1457d894018b421feb15d8e8e41e2d7a282d`
- post-operation mutation verification: true

No scoped implementation/input file was edited. No C-1 skeleton or historical evidence file was overwritten. Candidate-generated files under `v29/validation/candidate/`, orchestration files under `prompt-exports/`, and this Session C-2 report path are excluded from the scoped-worktree input digest by the frozen rule.

No git staging, commit, push, or worktree operation was performed.

## 8. Environmental and provenance limitations

1. Every uv invocation emitted deprecation warnings about `UV_NATIVE_TLS`/`native-tls`; uv also transiently reported `Uninstalled 1 package`/`Installed 1 package` while synchronizing the editable local package. `uv.lock` remained byte-identical at the hash above. This is an environment limitation, not a validator failure.
2. Host OS, Python/uv executables, installed wheel contents, and local PostgreSQL/pgembed binaries are outside repository-relative scope. The input bundle binds scoped repository bytes and fixed external identities; it is not a hermetic host-environment capture.
3. WI1 runner inventory rows for some validator/test files record older source hashes because WI2 later corrected scoped validation/test inputs. The machine execution evidence records those rows as `superseded_by_current_scoped_bytes` where applicable and binds the current scoped bytes. This is a provenance limitation to carry forward, not something WI3 was permitted to repair by editing scoped inputs.
4. The exact original execution time, host process identity, and machine environment of retry-1 are not reconstructed. Retry-1 remains exact-input historical mechanism evidence within its stated limits.

## 9. Updated status of baseline decision §12.1 items 1–7

| §12.1 item | C-2 updated status | reconciliation |
|---|---|---|
| 1. baseline manifest/profile static validation | **partially closed — c2-r1 package statically validates with real digest-direction edges; end-to-end multi-baseline/signoff/supersession validation still open** | The c2-r1 manifest, acceptance package, and evidence index all validate offline. The digest graph has 3 nodes and 2 one-way edges into the index, with no direction errors. This is materially stronger than the C-1 placeholder skeleton graph. Still open: only one v2 manifest exists, v1 lineage representation is not closed, signoff/supersession machine artifacts are absent, and multi-baseline/external-supersession mismatch validation is not end-to-end. |
| 2. foundation-v2 profile positive/negative evidence | **profile envelope and credit matrix verified offline; final evidence payload/partition unresolved** | The schema family and candidate evidence-index packaging validate. Packaging/validator negatives are now machine-packaged. However the final foundation-v2 vector partition and receipt/coverage payload remain missing, and no final evidence artifact exists. |
| 3. non-file artifact keys | **closed for the c2-r1 packaging/validator scope; final-candidate revalidation still required** | Positive recomputation succeeds for embedded step 5, section10, and the canonical scope-matrix section. The negative matrix has 32/32 cases ok, and the acceptance package now reports `closed_non_file_entries=2`. This closes the required packaging/validator non-file-key item for this exact c2-r1 input bundle only; it must be recomputed against any final frozen candidate input set. |
| 4. MIG-DRYRUN mechanism verification | **exact-input mechanism evidence available; final-candidate revalidation required** | Unchanged in substance. Retry-1 public report digest remains verified. Raw evidence and harness identities are fixed but unrecomputable because bytes are unavailable. Retry-1 was not rerun, and final-candidate migration mechanism revalidation was explicitly not attempted in C-2. |
| 5. G1-R scope-matrix full regression | **current ordinary regression subset packaged; full scope-matrix evidence package not proven** | Four ordinary regression commands are now machine-packaged with exit 0 and digest-bound canonical results, including the G1-R structural session profile. This improves C-1's unpackaged subset. It still does not cover every scope-matrix row and is not final-candidate evidence; the full scope-matrix regression package remains missing/`not_proven`. |
| 6. `g1r_mechanism_acceptance` input package | **schema-valid c2-r1 candidate package; aggregate remains `not_proven`** | The c2-r1 acceptance package validates and now has `closed_non_file_entries=2` and `missing_current_regression_entries=0`. It remains `not_proven` because 4 blocking unresolved items remain: accepted-deviation set, final-candidate revalidation, full-scope-matrix regression package, and foundation-v2 vector partition. |
| 7. independent review input completeness / recomputability | **evidence-index regenerated and validated; completeness `not_proven`** | The c2-r1 evidence index now binds real scoped worktree/input-bundle digests, candidate artifacts, regression evidence, negative-matrix evidence, non-file identities, and explicit stale/missing/unrecomputable states. It validates offline. Completeness remains `not_proven` because final vector partition, accepted-deviation set, full scope-matrix package, final-candidate migration mechanism revalidation, and historical lineage representation are still missing or unattempted. |

## 10. Evidence reuse classification

### 10.1 Reusable now, within stated limits

- The c2-r1 scoped-worktree/input-bundle/validator implementation digests are reusable as exact packaging-input identities for this candidate revision.
- The c2-r1 manifest, acceptance package, evidence index, negative matrix, regression evidence files, and static-validation evidence files are reusable as digest-bound candidate-review inputs.
- The four ordinary regression evidence files are reusable as ordinary current regression evidence for this exact input bundle only.
- The three static-validation evidence files are reusable as offline validator/schema/non-file recomputation evidence for this exact input bundle only.
- The packaging/validator negative matrix is reusable as evidence that the defined validator/packaging failure classes fail closed for this input bundle.
- Retry-1 is reusable only as exact-input disposable-scratch mechanism evidence within its documented limits.

### 10.2 Historical-only evidence

- Retry-1 raw evidence and harness digests are fixed external identities but historical-only/unrecomputable in this tree.
- G1 and G1-R signed/receipt/coverage/conformance/matrix/deviation materials remain immutable historical facts in their original scope.
- G1-R v3 acceptance evidence is represented as `historical_regression` with `credit:none` for foundation-v2 purposes.
- HIST-REVAL, failed-run-1, and INV-OFFLINE remain limited historical/diagnostic inputs as described in the C-1 report.

### 10.3 Explicitly `not_proven` or incomplete

- `g1r_mechanism_acceptance` aggregate input state: `not_proven`.
- Full scope-matrix regression package: missing/`not_proven`.
- Independent review input completeness: `not_proven`.
- Final foundation-v2 vector partition and receipt/coverage payload: missing.
- Accepted-deviation set: missing.
- Historical lineage representation: missing.
- Signoff/supersession machine schemas/artifacts and multi-baseline end-to-end validation: absent/open.

### 10.4 Requires final-candidate revalidation

- Migration mechanism validation against the final frozen candidate input set.
- Ordinary regression commands against the final frozen candidate input set.
- Non-file positive recomputation and negative-matrix evidence against the final frozen candidate input set.
- Static/schema/profile validation against final non-placeholder candidate artifacts.
- Evidence-index regeneration after final input freezing.

## 11. Remaining gaps and C-3 recommendations

Recommended C-3 sequence:

1. Freeze the final foundation-v2 vector partition and receipt/coverage payload; do not infer it from G1/G1-R historical artifacts.
2. Select and package an explicit accepted-deviation set, or keep deviations open. Do not silently inherit G1/G1-R deviations.
3. Define the full scope-matrix row set and produce a digest-packaged regression bundle covering every required row against the final frozen candidate input set.
4. Perform final-candidate migration mechanism revalidation as new evidence in a controlled disposable-scratch environment. Do not rerun or reinterpret retry-1 as final-candidate evidence.
5. Regenerate the candidate manifest, acceptance package, negative matrix, regression evidence, and evidence index as a new revision after final input freezing.
6. Close the machine representation for historical lineage, signoff, supersession, and multi-baseline digest-direction validation if those remain in the foundation-v2 packaging scope.
7. In a future implementation revision, consider separating static-validation evidence ids from the `c2-regression-...` helper naming and refreshing runner-inventory provenance. Do not retrofit those changes into the frozen c2-r1 inputs.
8. Preserve `credit_emitted:false` and all non-claims unless a later explicitly authorized final review process produces actual final evidence. This report itself creates no signoff or credit.

## 12. Hard-boundary compliance statement

WI3 stayed offline and within the scoped boundary:

- no network/provider access
- no production, managed, persistent, manual, or live target
- no migration implementation or SQL changes
- no MIG-DRYRUN retry-1 rerun
- no final-candidate migration mechanism revalidation
- no overwrite of C-1 skeletons or historical evidence
- no git staging, commit, push, or worktree operation
- no authorization/signoff artifact created or required

Final controlling statement: the c2-r1 evidence index is schema-valid and makes recomputability states explicit as a candidate review input for the exact c2-r1 package, but foundation-v2 acceptance remains `not_proven`, final-candidate revalidation remains required, and no credit or gate pass is emitted.
