**ACCEPTED**

# v25 M1 B1 r17h numeric-freeze package — independent review, revision 02

`blocking: []`

Date: 2026-11-17
Reviewer scope: independent static review plus the one mandated read-only `--check`
Revision: `r17h-numeric-freeze-rebind-02`
Worktree root (`ROOT`):

```text
/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
```

**The freeze was NOT executed.** I ran only the mandated `--check` invocation below. I did not run `FREEZE-R17H.py` without `--check`; I did not create `ROOT-NUMERIC-R17H-ALLOCATION.json`; I did not create `g1-archive/`, `freeze-01/`, `owner-home/`, `FREEZE-R17H-RESULT.json`, `FREEZE-R17H.stdout`, or `FREEZE-R17H.stderr`; I did not archive or modify G1; I did not start any PostgreSQL, prefix, FULL1, or FULL2; I did not modify any pinned file. The only file written by this review is this document.

This review ACCEPTS the pinned bytes reviewed here for exactly one root-authorized attempt. It is not an authorization to edit, hot-patch, revert, or re-freeze. Any byte change to the wrapper, spec, request, review, or any pinned input requires a new revision and a new independent review. The rejected revision `r17h-numeric-freeze-rebind-01` remains untouched evidence.

## 1. Prior rejection and verdict on revision 02

I read the prior independent review at `docs/reviews/v25-m1-b1-r17h-numeric-freeze-package-independent-review-2026-11-17.md` first. It is 35,385 bytes, SHA-256 `a849ca12cfc1032ddd4bcad9edd52b401499e336213545a448dee20a46ef5da7`, mode `0600`, and its first line is `**REJECTED**`. It rejected `r17h-numeric-freeze-rebind-01` with blocking findings B1–B4 and non-blocking findings N1–N13. I did not modify the prior review or the rejected revision; the rejected revision files still hash to the values recorded in the prior review (wrapper `0950a3aa…`, spec `be19aece…`, request `28954199…`, build script `8d2bc90a…`).

I independently verified revision 02 against the prior findings:

- **B1 is fixed.** The wrapper no longer compares the raw `pg_profile_sha256` to G1. It extracts the single `reference_capabilities.python.fixture_processes[scope=reference_child]` row, replaces the run-specific fixture-socket and probe-binary literals with `<fixture_socket>`/`<probe_binary>`, and compares the normalized policy line sequence and normalized `allowed_images`. Raw hash equality is recorded only as information.
- **B2 is fixed.** The wrapper no longer requires byte equality of the fresh debug probe binary with G1. It records the new binary hash/size as instance-specific evidence, requires exactly three build commands with `exit == 0`, requires a 64-character binary SHA-256 and positive size, and uses the 24,672 exact cases plus the three exact seed profiles as functional equivalence.
- **B3 is fixed on the archive-move path.** `attempt_consumed` starts `False`; it becomes `True` only after `os.link` + content verification + `os.unlink` + a missing-target check succeed. A failure before that point writes `FREEZE_NOT_STARTED` with `attempt_consumed=False`, removes the archive link and empty archive directory when possible, and leaves G1 in place. A not-started result is accepted for retry by the same package.
- **B4 is fixed on the evidence and final-write paths.** Evidence capture is non-raising for malformed `numeric-result.json`, records a pinned `parse_error`, and is called once. The result path is reserved with `O_EXCL | O_NOFOLLOW` before the archive move; the result is written through the reserved descriptor in a `finally` block; `FREEZE_VALIDATION_FAILED`, `FREEZE_EQUIVALENCE_FAILED`, and `FREEZE_INCOMPLETE` all reach that block.
- **N1–N13 are addressed** as described in sections 5 and 6, with the small residual non-blocking findings in section 6. None of those residuals is a reason to reject this revision before root allocation.

There are **no blocking findings**. The package is internally consistent, the mandated read-only check passes, and the semantic predicates that made revision 01 unsatisfiable are gone. The prior B1/B2 structural impossibility is not present in revision 02.

## 2. Mandated read-only check

Exact command, run from `ROOT`:

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-02/FREEZE-R17H.py --check
```

Exact stdout (one JSON line; stderr was empty), exit code `0`:

```json
{"environment_keys": ["HOME", "LANG", "LC_ALL", "PATH", "PYTHONDONTWRITEBYTECODE", "PYTHONHASHSEED", "TMPDIR", "UV_NO_ENV_FILE", "UV_NO_SYNC", "UV_OFFLINE", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "__CF_USER_TEXT_ENCODING"], "g1": {"mode": 384, "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/vectors/v6/canonical/pg_numeric.json", "sha256": "b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792", "size": 111716756}, "g1_allowed_images": [{"path": "<probe_binary>"}], "g1_profile_policy_sha256": "d93a2a09a609667beda50c8dacd7c69a6b85ea5520653bfa88053b652c803436", "source_aggregate": "23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d", "source_count": 750, "source_current_clean": true, "spec": {"mode": 384, "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-02/LITERAL-FREEZE-SPEC.json", "sha256": "44ac7008c8c356eee2f01bec133986b88a3c9b19c2a3069c94ad72248cebb47e", "size": 10223}, "status": "PACKAGE_CHECK_PASS", "wrapper": {"mode": 384, "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-02/FREEZE-R17H.py", "sha256": "81c456ebb6dfbae9de2fe2613aeb43be64510094a9e9bf10293448a504ef67ed", "size": 27291}}
```

`CHECK_EXIT=0`. `STDERR_REPR=''`.

Before and after the command:

- The revision directory contained exactly the four package files and nothing else:
  `BUILD-R17H-PACKAGE.py`, `FREEZE-R17H.py`, `LITERAL-FREEZE-SPEC.json`, `ROOT-NUMERIC-R17H-ALLOCATION.REQUEST.json`.
- No `g1-archive/`, `freeze-01/`, `owner-home/`, `FREEZE-R17H-RESULT.json`, `FREEZE-R17H.stdout`, `FREEZE-R17H.stderr`, or `ROOT-NUMERIC-R17H-ALLOCATION.json` existed before or after.
- G1 was byte-identical before and after:

```text
path:   v25/vectors/v6/canonical/pg_numeric.json
size:   111716756
sha256: b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792
mode:   0600 (384)
```

The check is real but narrow: `--check` runs `check_preconditions()` only. It does not run the post-freeze validation predicates. I therefore inspected those predicates statically and tested the normalizer independently in section 5.10.

## 3. Reviewed pins

Sizes are decimal bytes; hashes are SHA-256 over raw bytes. Modes are shown in octal and decimal. All were recomputed independently with read-only Python.

| Object | Size | SHA-256 | Mode |
|---|---:|---|---:|
| `LITERAL-FREEZE-SPEC.json` | 10223 | `44ac7008c8c356eee2f01bec133986b88a3c9b19c2a3069c94ad72248cebb47e` | `0600` (384) |
| `FREEZE-R17H.py` | 27291 | `81c456ebb6dfbae9de2fe2613aeb43be64510094a9e9bf10293448a504ef67ed` | `0600` (384) |
| `ROOT-NUMERIC-R17H-ALLOCATION.REQUEST.json` | 6316 | `e92e931837aabc89d5004e76b49a9255f3395f1b2b474253b88f364abe279fdc` | `0600` (384) |
| G1 `v25/vectors/v6/canonical/pg_numeric.json` | 111716756 | `b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792` | `0600` (384) |
| `v25/harness/m1_reference_os.py` | 3289 | `ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5` | `0644` (420) |
| `v25/vectors/generate_m1.py` | 20421 | `b3d869129d7c9fd53d9f53bcac06d8574b3db94f604ddac7c8ab9c94e969f1c8` | `0644` (420) |
| `v25/harness/m1_pgnum_probe.py` | 28885 | `548723a4693510232905407d904b4f73022a0d992c12b56ab6da0614aedbd3c3` | `0644` (420) |
| r17g `INPUTS-BEFORE.json` | 1214473 | `e3517900046fa56e0d70f95416ca2515f670ca38d55158067ed7335b71ecf900` | `0600` (384) |
| rejected review `…-2026-11-17.md` | 35385 | `a849ca12cfc1032ddd4bcad9edd52b401499e336213545a448dee20a46ef5da7` | `0600` (384) |

Cross-checks against the spec and request:

- `spec.inputs.reference_os` = actual `3289 / ef967bb9… / 420` — match.
- `spec.inputs.g1` = actual `111716756 / b174de1d… / 384` — match.
- `spec.inputs.generate_m1` = actual `20421 / b3d86912… / 420` — match.
- `spec.inputs.m1_pgnum_probe` = actual `28885 / 548723a4… / 420` — match.
- `spec.inputs.inputs_before` = actual `1214473 / e3517900… / 384` — match.
- `spec.wrapper` = actual `27291 / 81c456eb… / 384` — match.
- `request.pins.spec` = actual `10223 / 44ac7008… / 384` — match.
- `request.pins.wrapper` = actual `27291 / 81c456eb… / 384` — match.
- `request.pins.inputs` = `spec.inputs` — exact dictionary equality.
- `request.allocation_template.pins` = `spec.inputs` — exact dictionary equality.
- `request.allocation_template.spec` / `.wrapper` pins match actual bytes and modes.
- `spec.corrections.rejected_review` = actual rejected review `35385 / a849ca12… / 384` — match.
- `spec.inputs.environment_keys` has 14 keys and equals `sorted(spec.environment)` — match.

The pinned interpreter `/Users/wxl/Projects/pg-agent/.venv/bin/python` reports Python `3.12.11 (main, Sep 18 2025, 19:41:45) [Clang 20.1.4 ]` and `sys.get_int_max_str_digits() == 4300`, matching G1's frozen Python profile.

## 4. Inputs, 750-file baseline, and G1

The 750-file baseline is internally consistent:

- `INPUTS-BEFORE.json` has `source.files` with 750 entries, no duplicate paths, sorted by path.
- `sha256(canonical(source.files))` = `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`, exactly the declared `source.aggregate` and the spec/request pin. The canonical encoding used is `json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')`; its length is 95,758 bytes.
- I read all 750 current files with `files_identity(ROOT, paths)`. There are zero missing files, zero symlinks, and zero size/hash mismatches against the baseline: `current == old`, diff count 0.
- G1 is a member of that aggregate with the entry `111716756 / b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792`.
- The `m1_reference_os.py` entry in that baseline is the current `3289 / ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5`. This is the intended B1 fixture-provenance change, and the 750-file preflight requires this current baseline before the archive.
- After a successful re-freeze, the only expected 750-file change is exactly `v25/vectors/v6/canonical/pg_numeric.json`, which is the only delta the wrapper accepts.
- G1 is a regular file, not a symlink, mode `0600`, size 111,716,756, SHA-256 `b174de1d…`.

G1's own frozen document, read independently:

- `format = v25-m1-pgnum-numeric-reference`, `v = 1`, `scope = P0 numeric reference only`, `milestone_acceptance = false`.
- `cases = 24672`; `seed_profiles` has 3 entries with seeds `[0, 1, 25]`.
- `python = {version: 3.12.11 (main, Sep 18 2025, 19:41:45) [Clang 20.1.4 ], implementation: cpython, int_max_str_digits: 4300}`.
- `encoding = {server: UTF8, client: UTF8}`.
- `pg_profile_sha256 = 7eb98386f14d510d1d9a992e2e35c39a17dfbfd933e60075e580c0307f89f998`.
- `build_identity.binary` = `sha256 852efbc6d62301219e146f6bee03eee292cde7592859b054a9e117e7c07bb4c1`, `size 5249648`; three build commands with exits `[0, 0, 0]`.
- `source_before` and `source_after` each have 35 entries and are equal; the only difference from the current 35 inputs is `v25/harness/m1_reference_os.py` (`3056 / a85deb92…` in G1 vs `3289 / ef967bb9…` current). The wrapper does not compare new `source_before` to G1; it requires the new source pins to equal the current 35 inputs, which is correct for this intended re-freeze.
- G1's `reference_capabilities.python.fixture_processes` has exactly one `scope=reference_child` row. Its raw profile is the seven-line policy quoted in the prior review; its raw `profile_sha256` is `7eb98386…`; its `allowed_images` is one dict with `path` under `/private/var/folders/…/T/v25-p0-numeric-bj37cci7/target/debug/v25-p0-pgnum-probe`, `sha256 852efbc6…`, `size 5249648`.

## 5. Required checks

### 5.1 Root gate

I did not execute the wrapper without `--check`. Static inspection shows the required ordering:

- `main()` loads the spec, runs `check_preconditions()`, and returns `PACKAGE_CHECK_PASS` early when `--check` is present.
- Without `--check`, `check_allocation(spec)` reads `ALLOC_PATH`. A missing allocation raises `FileNotFoundError` (an `OSError`); the handler prints `ROOT_ALLOCATION_REQUIRED` and returns exit `3`.
- The allocation gate is before `ensure_private_dir(HOME)`, `reserve_result()`, any archive operation, and any subprocess. A no-allocation run therefore cannot create owner-home, archive, freeze-01, result, stdout, stderr, or start PG/G1 operations.
- `check_allocation()` enforces `format == v25-b1-root-numeric-freeze-allocation.v1`; `root_allocated`, `freeze_authorized`, `production_authorized` all `True`; `prefix_authorized`, `full1_authorized`, `full2_authorized` all `False`; opportunity and revision equal to the spec; `attempts == 1`; `retry_authorized is False`; `package_review_status == ACCEPTED`; review path equal to the -02 path; review SHA-256/size/mode; review first non-whitespace line `**ACCEPTED**`; spec SHA-256/size/mode; wrapper SHA-256/size/mode; `spec.wrapper` equal to the running wrapper; `alloc['pins'] == spec['inputs']`; `created_at >= spec['created_at']`; `created_at >= review_mtime`.
- No allocation file exists in the revision directory. The request is `AWAITING_ROOT_AUTHORIZATION` and does not itself authorize; its `allocation_template` is the shape root is expected to fill and pin.

The root gate therefore fails closed. The residual non-blocking gaps are listed as R1, R5, R6, and R7 in section 6; none lets a no-allocation run touch G1 or PG.

### 5.2 One-shot lifecycle

The intended lifecycle is present in the pinned wrapper:

- `attempt` starts `False` (`FREEZE-R17H.py:373`) and `attempt_consumed` starts `False` (`:342`).
- The result path is reserved before the archive (`:330`, `reserve_result()` at `:255–262`) with `O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW`, mode `0600`.
- `g1_raw` is read; `g1-archive` is created with `exist_ok=False`; G1 is hard-linked to the archive with exclusive `os.link(..., follow_symlinks=False)`; the archive link is pinned and its SHA-256/size are compared to `g1_raw`; only then is `TARGET` unlinked and checked absent. `attempt` becomes `True` only after those steps (`:377–389`).
- A failure before `attempt` sets `status = FREEZE_NOT_STARTED`, leaves `attempt_consumed=False`, and, if the archive link exists while G1 remains, unlinks the archive link; the finalizer removes an empty `g1-archive` directory (`:506–532`). G1 remains in place.
- A `FREEZE_NOT_STARTED` result is explicitly accepted by `check_preconditions()` (`:189–196`) and by `reserve_result()` (`:255–262`), so the same package can retry after a genuine pre-attempt failure. The not-started result is unlinked and re-reserved on retry.
- After a consumed attempt, `check_preconditions()` rejects the existing result (`result_exists`) and the `g1-archive`/`freeze-01` existence checks also fail; there is no retry loop or fallback.
- If the subprocess returns 0 but leaves no target, the finalizer restores G1 from `g1_raw` with `private_file_excl` and marks `g1_restored=True` (`:520–526`). `FREEZE_INCOMPLETE` reaches the same finalizer.
- The result is written through the reserved descriptor in a `finally` block (`:552–555`), then closed. `FREEZE_VALIDATION_FAILED`, `FREEZE_EQUIVALENCE_FAILED`, and `FREEZE_INCOMPLETE` all reach that write.
- The archive move is exclusive (`os.link` fails if the archive name exists), and the content is verified before G1 is unlinked. The race residuals are R3/R4 in section 6; no normal-path defect was found.

### 5.3 Inputs and pins

All assigned pins match actual bytes and modes, as shown in section 3. G1 is 111,716,756 / `b174de1d…`, mode `0600`, regular file. The 750-file aggregate is `23eab867…`; all 750 current files currently match the baseline. The 14 environment keys are exactly the spec list. `generate_m1.py` and `m1_pgnum_probe.py` pins match. The r17g `INPUTS-BEFORE.json` is intact. The archive/evidence/result/stdout/stderr paths are absent. The current 750-file preflight is performed before the archive move and requires `current == old`.

### 5.4 Command and environment

`spec.command` is exactly:

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python
-I
-B
ROOT/v25/vectors/generate_m1.py
--freeze-pgnum
--evidence-dir
ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-02/freeze-01/evidence
```

`spec.cwd` is `ROOT`; `timeout_s` is 7200; the evidence path is fresh and under the revision; the environment is exactly the 14 keys below, with no `PG*` or provider keys and `UV_OFFLINE=1`:

```text
HOME
LANG
LC_ALL
PATH
PYTHONDONTWRITEBYTECODE
PYTHONHASHSEED
TMPDIR
UV_NO_ENV_FILE
UV_NO_SYNC
UV_OFFLINE
XDG_CACHE_HOME
XDG_CONFIG_HOME
XDG_DATA_HOME
__CF_USER_TEXT_ENCODING
```

The wrapper executes `subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, timeout=7200)` with the pinned interpreter. No provider/network path is present. The pre-existing-PostgreSQL check now covers `pginstall/bin/postgres`, `v25-m0-pg-`, `pgrep -x postgres`, `pgrep -x pg_ctl`, and `pgrep -x initdb`; the mandated `--check` ran those checks and found no matching process. Residual narrowness is R9.

### 5.5 Semantic validation

The wrapper's post-freeze validation is materially stronger and no longer contains the unsatisfiable B1/B2 predicates:

- `numeric_document(new)` is called at `:426`. It validates the new document, including the exact 24,672 deterministic/seed cases, the exact three seed profiles, the new Python/encoding profile, the new response artifact digest/count/binding, and `validate_capabilities(..., mode='numeric', expected_queries=len(cases))`.
- `len(new_cases) == 24672`, `new['cases'] == g1['cases']`, and `new['seed_profiles'] == g1['seed_profiles']` are required (`:448–449`, `:498–500`). This is exact functional equivalence, not a count-only check.
- `new['python'] == g1['python']` and `new['encoding'] == g1['encoding']` are required (`:450–451`).
- `reference_child_row(new)` extracts exactly one `reference_child` row. `normalize_profile()` replaces the two run-specific literals; `normalize_images()` reduces the dict images to normalized paths. `g1_norm == new_norm` and `g1_images == new_images` are required (`:428–434`, `:498–500`). Raw `pg_profile_sha256` equality is recorded as `pg_profile_sha256_raw_equal_g1` but is not required.
- `build_commands_ok` requires exactly three commands with `exit == 0`; `build_binary_hash_ok` requires a 64-character SHA-256 and positive size. `build_binary_equal_g1` is recorded as instance-specific information but is not required. The `ok` predicate at `:498–502` includes the commands and hash-shape checks and excludes binary byte equality.
- `source_pins_current` requires `new['source_before'] == new['source_after'] == files_identity(ROOT, INPUTS)` with the current 3,289-byte `m1_reference_os.py` (`:452–453`).
- `delta` is computed against the 750 baseline and must equal exactly `['v25/vectors/v6/canonical/pg_numeric.json']`; `new_aggregate` is computed and recorded (`:454–460`, `:490–494`).
- `numeric_result_pass` requires `parse_error is None`, `status == PASS`, `exit == 0`, `cases == 24672`, and `vector_sha256 == sha256(TARGET)` (`:461–465`, `:495`).
- The final `ok` predicate is the conjunction of the case/seed/python/encoding/profile-policy/allowed-images/build-command/hash-shape/source/delta/numeric-result predicates. A successful freeze therefore cannot be marked `FREEZE_SUCCEEDED` while any of those structural equivalences is false.

The only semantic checks that are recorded but not required are exactly the instance-specific ones the spec declares non-required: raw profile hash equality and build-binary byte equality. That is the intended B1/B2 correction.

### 5.6 Stop boundary

The revision directory contains only the four package files; no r17h build/qualification, no PREPARE/prefix, no FULL1/FULL2, and no B1 release artifact. `BUILD-R17H-PACKAGE.py` only writes the spec and request; it creates no allocation and runs no PG. `FREEZE-R17H.py` only invokes `generate_m1.py --freeze-pgnum` after the allocation gate. The spec `stop_before` is `['r17h build/qualification', 'r17h PREPARE/prefix', 'FULL1', 'FULL2', 'B1 release']`. No pin edit, revert, or hot patch exists. The result is a numeric-freeze result (`scope = P0 numeric reference only`, `milestone_acceptance = false`) and does not claim B1.

### 5.7 Code paths inspected

I inspected the following paths directly in the pinned wrapper and the pinned dependencies:

- The `finally`/`except` flow (`FREEZE-R17H.py:377–555`): `BaseException` is caught during the attempt, the pre-attempt branch distinguishes `FREEZE_NOT_STARTED`, the target-present branch distinguishes `FREEZE_VALIDATION_FAILED`, and the target-absent branch distinguishes `FREEZE_FAILED`; the finalizer restores G1 only when the attempt consumed the archive and no target exists, pins archive/target when present, and writes the result through the reserved fd.
- Result fd reservation/write/close (`:255–273`, `:330`, `:552–555`): `O_EXCL | O_NOFOLLOW`, `lseek`/`ftruncate`, write loop, `fsync`, close in `finally`.
- `FREEZE_NOT_STARTED` cleanup/retry (`:506–515`, `:527–532`, `:189–196`, `:255–262`): archive link unlink, empty dir removal, valid not-started result accepted and re-reserved.
- Archive race (`:379–389`): exclusive `os.link`, content pin, unlink, missing-target check.
- 750-file preflight (`:165–172`): baseline count/aggregate, `files_identity` current equality.
- `allowed_images` dict normalization (`:123–140`): path extraction and probe-path replacement; G1/new path-only equality is intentional for the instance-specific probe binary; `validate_python` independently validates the image hash/size against the new artifact.
- Build commands/binary checks (`:436–447`, `:498–502`): three commands, all exit 0, 64-character hash, positive size, no byte equality.
- Allocation `created_at` comparison (`:248–251`): `>= spec.created_at` and `>= review_mtime`; residual string-format gap is R6.
- Review first-line check (`:234–235`): first non-whitespace line equals `**ACCEPTED**`; residual leading-blank-line gap is R1.
- Mode pins (`:84–87`, `:229–246`): `check_pin` compares mode; allocation review/spec/wrapper pins compare mode; `spec.wrapper` compares mode.
- Owner-home symlink checks (`:90–100`, `:180–182`): all components up to `ROOT` are checked for symlinks; existing leaf dirs must be non-symlink directories; new dirs are 0700.
- `pgrep` patterns (`:199–205`): the five patterns listed in 5.4; return codes 0/1 accepted; non-empty stdout fails.

No normal-path G1/PG safety defect was found. The residuals are recorded in section 6.

### 5.8 Spec and request consistency

- The spec's wrapper pin equals the actual wrapper; the request's spec pin equals the actual spec; all request pins match actual bytes and modes.
- The request's `allocation_template.pins` is exactly `spec.inputs`; the request's top-level `pins.inputs` is also exactly `spec.inputs`.
- The request is `AWAITING_ROOT_AUTHORIZATION`, has no top-level allocation, and does not itself authorize the freeze. Its allocation template is complete for root: review path/mode/hash/size, spec/wrapper pins, revision, opportunity, flags, attempts, retry, pins, and a `<root_created_at>` placeholder.
- The review path in the spec, request, and wrapper is the -02 path:
  `docs/reviews/v25-m1-b1-r17h-numeric-freeze-package-independent-review-02-2026-11-17.md`.
- This document is new at the -02 path. It is not the rejected -01 review (`a849ca12…`, 35,385 bytes) and is not a copy of it. The post-write SHA-256/size/mode of this document are computed after writing and reported to root for the allocation pin; the document is deliberately not self-pinned inside its own bytes.

### 5.9 Read-only check result

The exact check above exited `0`, printed `PACKAGE_CHECK_PASS`, produced no side files, and left G1 at 111,716,756 / `b174de1d…`, mode `0600`. It did not create the archive, `freeze-01`, result, stdout, stderr, owner-home, or allocation, and it did not modify G1. No PostgreSQL was started or contacted.

## 6. Normalizer test

I tested the B1 normalization independently, without running PG, using G1's actual `reference_child` row:

- G1 raw profile (seven lines) has raw SHA-256 `7eb98386f14d510d1d9a992e2e35c39a17dfbfd933e60075e580c0307f89f998`.
- I substituted the two random temp prefixes with synthetic `/tmp/v25-m0-pg-abc` and `/tmp/v25-p0-numeric-xyz` paths. The synthetic raw profile SHA-256 is `e2a32cfc7b13f6d5eeeedbbfdd3c778ef1cb9bfa908418ecb6c2e33e99a1a683`, which differs from G1's raw hash as expected.
- An independent regex normalizer and the wrapper's `normalize_profile()` both produced the same normalized line sequence for G1 and the synthetic profile. Both normalized policy hashes are:
  `d93a2a09a609667beda50c8dacd7c69a6b85ea5520653bfa88053b652c803436`.
- The G1 `allowed_images` raw dict is
  `[{"path": "/private/var/folders/…/T/v25-p0-numeric-bj37cci7/target/debug/v25-p0-pgnum-probe", "sha256": "852efbc6…", "size": 5249648}]`.
  After normalization both G1 and the synthetic profile produce exactly
  `[{"path": "<probe_binary>"}]`.
  The raw image dicts differ (expected, due to the instance-specific binary path/hash/size), while the normalized path sequences are identical.
- The wrapper's `normalize_images()` agrees with the independent normalizer on both inputs.
- This confirms that B1's normalized policy/allowed-images predicate is satisfiable on a fresh run and no longer requires raw `pg_profile_sha256` equality.

## 7. Non-blocking findings and exact fixes

Blocking findings: **none**. The following residuals are non-blocking for this root allocation; each is a hardening or handoff item for a future revision, not a reason to reject revision 02. The actual reviewed bytes, the actual G1 profile, and the actual review first line are correct today.

### R1 — Review first-line check is not byte-exact

`check_allocation()` does:

```python
lines = REVIEW_PATH.read_bytes().lstrip().splitlines()
require(bool(lines) and lines[0].strip() == b'**ACCEPTED**', 'allocation_review_verdict')
```

This accepts leading blank lines and trailing spaces on the first non-whitespace line. The actual -02 review starts exactly with `**ACCEPTED**`, so the current gate passes correctly; this is a governance hardening item, not a current failure. Exact fix: compare the first raw line without `lstrip()`/`strip()`, for example `raw.split(b'\n', 1)[0] == b'**ACCEPTED**'`, or require `raw.startswith(b'**ACCEPTED**\n')`.

### R2 — `PRE_ATTEMPT_FAILED` does not write the promised `FREEZE_NOT_STARTED` result

The spec `failure_policy.not_started_result_written` and the wrapper docstring say a pre-attempt failure writes `FREEZE_NOT_STARTED` with `attempt_consumed=False`. Failures inside the archive-move `try` do that correctly. However, an `ensure_private_dir(HOME)` or `reserve_result()` failure returns the distinct stdout status `PRE_ATTEMPT_FAILED` with exit 2 and writes no result file. This does not consume the attempt, does not touch G1, and does not start PG, so it is non-blocking; the operator still sees a stable stdout status. Exact fix: if the result path is available, write a `FREEZE_NOT_STARTED`/`attempt_consumed=false` result for those pre-attempt failures too; if reservation itself fails, do not unlink an existing valid not-started result until the replacement fd is secured, and print a stable status.

### R3 — Result reservation precedes an unguarded result-construction window

`reserve_result()` opens the result fd at `:330`, but the result dict is constructed immediately after with four `pin()` calls (`ALLOC_PATH`, `SPEC_PATH`, `SELF`, `REVIEW_PATH`) outside the `try/finally` that begins at `:377`. If one of those pins raises (for example, a file disappears in that small window), the reserved result remains zero bytes, the fd is not closed, and the final status JSON is not printed. This is a narrow failure-path gap, not a normal-path defect. Exact fix: build the result dict before reserving the result, or move the reservation and construction inside a guarded block whose `finally` writes/closes the reserved fd.

### R4 — Archive verification is content-based, not inode-based

`os.link(..., follow_symlinks=False)` is exclusive and `pin(ARCHIVE)` verifies the archive bytes, but the verification follows a symlink if one is swapped in after the link. A concurrent actor able to replace `ARCHIVE` with a symlink to `TARGET` in that window could make the subsequent `os.unlink(TARGET)` leave a dangling archive. The revision directory is 0700 and operator-controlled, so this is a residual TOCTOU rather than an observed defect. Exact fix: after `os.link`, `lstat` both names and require the same `(st_dev, st_ino)` and `not ARCHIVE.is_symlink()` before unlinking `TARGET`; or use an exclusive move primitive with no-replace semantics.

### R5 — Absence checks use `Path.exists()`, so dangling symlinks can pass preflight

`check_preconditions()` uses `not (REV / 'g1-archive').exists()`, `not FREEZE_DIR.exists()`, `not ARCHIVE.exists()`, `not EVIDENCE.exists()`, and `not STDOUT_PATH.exists()/STDERR_PATH.exists()`. `Path.exists()` follows symlinks and is false for a dangling symlink. A dangling symlink at `freeze-01` or `stdout` could pass preflight and then fail after `attempt=True`, consuming the one-shot without a freeze. There is no such entry in the reviewed tree; this is environmental-tamper hardening. Exact fix: use `os.path.lexists()` or explicit `is_symlink()` checks for every exclusive output path, and fail before the archive if any name exists in any form.

### R6 — `created_at` comparison is lexicographic and unvalidated

`alloc['created_at'] >= spec['created_at']` and `>= review_mtime` rely on fixed-width UTC strings. A malformed but lexicographically larger string would pass; a non-string raises a handled `TypeError`. Root controls the allocation, so this is non-blocking. Exact fix: parse both with `datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')` (aware UTC) and compare datetimes, and require the exact format.

### R7 — Minor type-strictness gaps in boolean/integer comparisons

`alloc['attempts'] == 1` accepts `True` (because `True == 1`); `c.get('exit') == 0` accepts `False`; and `build_binary_hash_ok` requires length 64 but not hexadecimal characters. The actual allocation template, build exits, and G1/new hashes are correct integers/hex today. Exact fix: use `type(alloc['attempts']) is int and alloc['attempts'] == 1`; `type(c.get('exit')) is int and c.get('exit') == 0`; and `re.fullmatch(r'[0-9a-f]{64}', value)` for binary hashes.

### R8 — `spec.inputs.source_count` is not compared in preconditions

`check_preconditions()` checks `len(old) == 750`, the aggregate formula, and `current == old`, but not `spec['inputs']['source_count'] == 750`. The spec field is pinned and the actual value is 750, so this is a consistency hardening item. Exact fix: `require(spec['inputs']['source_count'] == len(old) == 750, 'package_source_count')`.

### R9 — PostgreSQL pre-existing check is improved but not exhaustive

The five `pgrep` patterns cover the known pgembed path, the fixture temp prefix, and exact `postgres`/`pg_ctl`/`initdb` names. A process with a renamed executable, a `postmaster` name, or an unusual argv could be missed. The freeze uses a private fixture, and `--check` observed no matching process, so this is non-blocking. Exact fix: document the narrower scope or add a bounded `ps` scan for `postgres`/`pg_ctl`/`initdb` substrings in addition to the exact patterns.

### R10 — File durability does not fsync the containing directory

`write_excl()` and `write_reserved()` fsync file contents but not the revision directory entry. A hard crash after the archive move can leave a result/stdout/stderr name unflushed. This is a durability hardening item, not a normal-path defect. Exact fix: best-effort `os.open(REV, os.O_RDONLY)` + `os.fsync()` on the parent directory after creating/moving the result, stdout, and stderr.

## 8. What passes

- The four package files exist and are byte/mode-pinned as declared.
- The spec, wrapper, request, G1, reference OS, generator, probe, and r17g baseline pins all match actual bytes and modes.
- G1 is 111,716,756 / `b174de1d…`, mode 0600, not a symlink; the 750-file aggregate is `23eab867…`; all 750 current files match the baseline today.
- The G1 reference-child raw profile hash is `7eb98386…`; its normalized policy hash is `d93a2a09…`; its normalized allowed_images are `[{"path": "<probe_binary>"}]`.
- The normalizer test proves the fresh synthetic profile normalizes to the same policy line sequence and normalized allowed_images while the raw profile hash differs.
- G1 has 24,672 cases, 3 seed profiles `[0, 1, 25]`, Python 3.12.11, UTF-8, and the expected build binary `852efbc6… / 5249648`.
- The spec command, cwd, 14-key environment, timeout 7200, and fresh evidence path are correct.
- The 750-file preflight runs before the archive and currently finds zero drift.
- The archive move is exclusive and content-verified; `attempt_consumed` is set only after the move; pre-attempt failures inside the archive block produce `FREEZE_NOT_STARTED` with cleanup and retry; a consumed attempt is not retryable.
- The result path is reserved with `O_EXCL | O_NOFOLLOW`; evidence capture is non-raising for malformed numeric results; the result is written in a `finally` block on validation/equivalence/incomplete paths.
- `BUILD-R17H-PACKAGE.py` is not self-authorizing; the request is `AWAITING_ROOT_AUTHORIZATION`; no allocation or PG is created by the build or the check.
- The mandated `--check` exits 0, prints `PACKAGE_CHECK_PASS`, creates no side files, and leaves G1 unchanged.
- The stop boundary is intact: no r17h build/qualification, no PREPARE/prefix, no FULL1/FULL2, no B1 claim, no pin edit/revert/hot patch.
- The request's `allocation_template.pins` equals `spec.inputs`; the review path is the -02 path; this document is distinct from the rejected -01 review.

## 9. Verdict

**ACCEPTED.** The pinned revision 02 package may proceed to root allocation exactly as reviewed. The prior B1–B4 blocking findings are fixed, the mandated read-only check passes, and the remaining findings are non-blocking hardening items that do not affect the normal-path G1/PG safety or the semantic freeze equivalence.

The freeze was **NOT** executed. No PostgreSQL was started or contacted. No root allocation, G1 archive, `freeze-01`, result, stdout, stderr, or owner-home was created by this review. G1 remains 111,716,756 bytes / `b174de1d…` / mode 0600. The 750-file aggregate remains `23eab867…`.

Root may create `ROOT-NUMERIC-R17H-ALLOCATION.json` with the exact spec.inputs pins, the -02 review pin, `attempts=1`, `retry_authorized=false`, `package_review_status=ACCEPTED`, and a `created_at` not earlier than both the spec and this review's mtime, then execute the wrapper exactly once. Any change to the pinned bytes, any consumed attempt, or any need to retry after a consumed attempt requires a new revision and a new independent review; do not hot-patch or edit pins.
