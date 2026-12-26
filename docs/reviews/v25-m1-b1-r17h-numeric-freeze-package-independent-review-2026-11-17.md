**REJECTED**

# v25 M1 B1 r17h numeric-freeze package — independent review

`blocking: [B1, B2, B3, B4]`

Date: 2026-11-17
Reviewer scope: independent static review plus the one mandated read-only `--check`
Revision: `r17h-numeric-freeze-rebind-01`
Worktree root (`ROOT`):

```text
/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
```

**The freeze was NOT executed.** I ran only the mandated `--check` invocation below. I did not run `FREEZE-R17H.py` without `--check`; I did not create `ROOT-NUMERIC-R17H-ALLOCATION.json`; I did not create `g1-archive/`, `freeze-01/`, `FREEZE-R17H-RESULT.json`, `FREEZE-R17H.stdout`, or `FREEZE-R17H.stderr`; I did not archive or modify G1; I did not start any PostgreSQL, prefix, FULL1, or FULL2; I did not modify any pinned file. The only file written by this review is this document.

This is not a request for a new attempt. It rejects the current pinned package. Do not allocate the opportunity and do not execute the wrapper.

## 1. Mandated read-only check

Exact command, run from `ROOT`:

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-01/FREEZE-R17H.py --check
```

Exact stdout (one JSON line; stderr was empty), exit code `0`:

```json
{"environment_keys": ["HOME", "LANG", "LC_ALL", "PATH", "PYTHONDONTWRITEBYTECODE", "PYTHONHASHSEED", "TMPDIR", "UV_NO_ENV_FILE", "UV_NO_SYNC", "UV_OFFLINE", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "__CF_USER_TEXT_ENCODING"], "g1": {"mode": 384, "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/vectors/v6/canonical/pg_numeric.json", "sha256": "b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792", "size": 111716756}, "source_aggregate": "23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d", "source_count": 750, "spec": {"mode": 384, "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-01/LITERAL-FREEZE-SPEC.json", "sha256": "be19aece96b66404dec4ee3e3ba2082ac4b7c55e8051375182d4d57f17a25c58", "size": 7115}, "status": "PACKAGE_CHECK_PASS"}
```

`CHECK_EXIT=0`.

Before and after that command, the revision directory contained exactly these four files and nothing else:

```text
BUILD-R17H-PACKAGE.py
FREEZE-R17H.py
LITERAL-FREEZE-SPEC.json
ROOT-NUMERIC-R17H-ALLOCATION.REQUEST.json
```

No `g1-archive/`, `freeze-01/`, `owner-home/`, result file, stdout file, stderr file, or allocation file appeared. G1 was byte-identical before and after:

```text
path:   v25/vectors/v6/canonical/pg_numeric.json
size:   111716756
sha256: b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792
mode:   100600
mtime:  1794214197
```

The `PACKAGE_CHECK_PASS` result is therefore real but narrow: `--check` runs only `check_preconditions()`. It does not run the post-freeze validation predicates that make this package impossible to pass (B1 and B2 below).

## 2. Reviewed pins

Sizes are decimal bytes; hashes are SHA-256 over the raw bytes. All were recomputed independently with read-only Python.

| Object | Size | SHA-256 | Mode |
|---|---:|---|---:|
| `LITERAL-FREEZE-SPEC.json` | 7115 | `be19aece96b66404dec4ee3e3ba2082ac4b7c55e8051375182d4d57f17a25c58` | 0600 |
| `FREEZE-R17H.py` | 15681 | `0950a3aaf9f916ccc98a57890b0b3caca09b87c045e106d1b023529f81f74a69` | 0600 |
| `ROOT-NUMERIC-R17H-ALLOCATION.REQUEST.json` | 3035 | `28954199e973a595652862c5eec9bd54464408f09abcb4eb1e3160db1b050132` | 0600 |
| G1 `v25/vectors/v6/canonical/pg_numeric.json` | 111716756 | `b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792` | 0600 |
| `v25/harness/m1_reference_os.py` | 3289 | `ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5` | 0644 |
| `v25/vectors/generate_m1.py` | 20421 | `b3d869129d7c9fd53d9f53bcac06d8574b3db94f604ddac7c8ab9c94e969f1c8` | 0644 |
| `v25/harness/m1_pgnum_probe.py` | 28885 | `548723a4693510232905407d904b4f73022a0d992c12b56ab6da0614aedbd3c3` | 0644 |
| r17g `INPUTS-BEFORE.json` | 1214473 | `e3517900046fa56e0d70f95416ca2515f670ca38d55158067ed7335b71ecf900` | 0600 |

Cross-checks against the spec and request:

- `spec.inputs.reference_os` = actual `3289 / ef967bb9…` — match.
- `spec.inputs.g1` = actual `111716756 / b174de1d…` — match.
- `spec.inputs.generate_m1` = actual `20421 / b3d86912…` — match.
- `spec.inputs.m1_pgnum_probe` = actual `28885 / 548723a4…` — match.
- `spec.inputs.inputs_before` = actual `1214473 / e3517900…` — match.
- `spec.wrapper` = actual `15681 / 0950a3aa…` — match.
- `request.pins.spec` = actual `7115 / be19aece…` — match.
- `request.pins.wrapper` = actual `15681 / 0950a3aa…` — match.
- `request.pins.g1` = actual `111716756 / b174de1d…` — match.
- `request.pins.reference_os` = actual `3289 / ef967bb9…` — match.
- `request.pins.inputs_before` = actual `1214473 / e3517900…` — match.
- `request.pins.source_aggregate` = actual aggregate below — match.

The pinned interpreter `/Users/wxl/Projects/pg-agent/.venv/bin/python` reports Python `3.12.11 (main, Sep 18 2025, 19:41:45) [Clang 20.1.4 ]` and `sys.get_int_max_str_digits() == 4300`, matching G1's frozen Python profile. The venv path is a symlink, but it resolves to the pinned 3.12.11 interpreter.

## 3. Inputs, aggregate, and G1

The 750-file baseline is internally consistent:

- `INPUTS-BEFORE.json` has `source.files` with 750 entries, no duplicate paths, sorted by path.
- `sha256(canonical(source.files))` = `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`, exactly the declared `source.aggregate` and the spec/request pin. The canonical encoding used is `json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')`; its length is 95,758 bytes.
- G1 is a member of that aggregate with the entry `111716756 / b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792`.
- The `m1_reference_os.py` entry in that baseline is already `3289 / ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5`.
- I read all 750 current files. There are zero missing files, zero symlinks, and zero size/hash mismatches against the baseline. After a successful re-freeze, the only expected change is therefore exactly `v25/vectors/v6/canonical/pg_numeric.json`, as the spec says.

G1's own frozen document, read independently:

- `format = v25-m1-pgnum-numeric-reference`, `v = 1`, `scope = P0 numeric reference only`, `milestone_acceptance = false`.
- `cases = 24672`; `seed_profiles` has 3 entries with seeds `[0, 1, 25]`.
- `python = {version: 3.12.11 (main, Sep 18 2025, 19:41:45) [Clang 20.1.4 ], implementation: cpython, int_max_str_digits: 4300}`.
- `encoding = {server: UTF8, client: UTF8}`.
- `pg_profile_sha256 = 7eb98386f14d510d1d9a992e2e35c39a17dfbfd933e60075e580c0307f89f998`.
- `build_identity.binary` = `sha256 852efbc6d62301219e146f6bee03eee292cde7592859b054a9e117e7c07bb4c1`, `size 5249648`; three build commands.
- `source_before` and `source_after` each have 35 entries and are equal.

The context claim about the 35 numeric inputs is confirmed: 34 of 35 match current bytes; the only drift is `v25/harness/m1_reference_os.py`:

```text
G1 source_before: 3056 / a85deb9267fcca376289c2a0f0785f245f710c1b1cfbce8d642db7e49f04d7dc
current:          3289 / ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5
```

The current file is the B1 fixture-provenance change described in the context: `PG_BIN`/`PG_TOOLS` plus a `fixture_policy()` that records the native PostgreSQL binaries as fixture sources instead of the pgembed Python tree. I compared it with an old 3,056-byte copy and confirmed that the change alters fixture provenance only; the fixture sandbox profile string and its allowed images are otherwise the same. The decision to keep 3,289 and re-freeze, rather than revert or hand-edit G1, is consistent with the raw bytes.

## 4. Required checks

### 4.1 Root gate — PASS for the required flags, with two weaknesses

`FREEZE-R17H.py` without an allocation does not touch G1 or PG. `main()` runs `check_preconditions()`, then `check_allocation()`; a missing/invalid allocation raises and returns `ROOT_ALLOCATION_REQUIRED` with exit 3, before `owner-home`, `g1-archive`, or any subprocess. `check_allocation()` (lines 117–142) enforces:

- `format == v25-b1-root-numeric-freeze-allocation.v1`
- `root_allocated is True`, `freeze_authorized is True`, `production_authorized is True`
- `prefix_authorized is False`, `full1_authorized is False`, `full2_authorized is False`
- `opportunity` matches the spec
- `attempts == 1` and `retry_authorized is False`
- `package_review_status == ACCEPTED`
- review SHA-256 and size equal the actual review file, and the review contains the acceptance literal
- spec SHA-256/size equal the actual spec
- wrapper SHA-256/size equal the actual running wrapper
- `spec.wrapper` equals the actual running wrapper
- `alloc.pins == spec.inputs`

No flag bypass or TOCTOU that would let a no-allocation run touch G1 was found. Two weaknesses are recorded as non-blocking findings N1/N2: `check_pin()` ignores the pinned mode, and the review check accepts the acceptance literal anywhere in the document rather than requiring it at the start. The latter is deliberately not exploitable by this rejected document, which contains no acceptance literal.

### 4.2 One-shot lifecycle — PASS on the nominal path; blocking failure-path bugs B3/B4

The intended lifecycle is present:

- Precondition failure returns exit 2 with `PRECONDITION_FAILED` and writes no result.
- `os.replace(TARGET, archive)` moves G1; after that the wrapper does not retry.
- Result, stdout, stderr, archive parent, and `freeze-01` are created with `O_EXCL`/`exist_ok=False`; their absence is checked before the move.
- If the subprocess returns 0 but no target exists (`FREEZE_INCOMPLETE`), the finalizer at lines 315–317 restores G1 from `g1_raw` when `not TARGET.exists() and archive.is_file()`. I specifically checked this path; it is not missing.
- If a new target exists and validation/equivalence fails, the exception path and finalizer preserve it (status `FREEZE_VALIDATION_FAILED` / `FREEZE_EQUIVALENCE_FAILED`), and no retry is possible because `g1-archive/`, `freeze-01/`, and the result now exist.
- There is no retry loop or fallback pin edit.

However, two failure-path defects are blocking for a one-shot ledger:

- **B3:** `result['attempt_consumed']` is hardcoded `True` at line 215, before `archive.parent.mkdir()` and `os.replace()`. If either fails, G1 is still present and the attempt never started, but the result claims it was consumed and `retry_authorized` is false. This violates the package's own stated rule that moving G1 into the archive starts the attempt.
- **B4:** `capture_evidence()` calls `json.loads()` on `numeric-result.json` without a guard (line 152). It is called inside the try (line 246) and again after the try (line 322). A malformed/truncated `numeric-result.json` raises in the first call (caught as `FREEZE_VALIDATION_FAILED`), then raises again in the second call outside any handler. The new target is preserved, but no `FREEZE-R17H-RESULT.json` and no final stdout JSON are written. The one-shot record is lost exactly when a validation failure needs to be documented.

### 4.3 Inputs and pins — PASS

All eight assigned pins match actual bytes; G1 is 111,716,756 / `b174de1d…`; the aggregate is 750 files / `23eab867…`; the 14 env keys are exactly the spec list; `generate_m1.py` and `m1_pgnum_probe.py` pins match; the r17g `INPUTS-BEFORE.json` is fresh and intact; the archive/evidence/result/stdout/stderr paths are absent; G1 is a regular file, not a symlink, mode 0600.

### 4.4 Command and environment — PASS

`spec.command` is exactly:

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python
-I
-B
ROOT/v25/vectors/generate_m1.py
--freeze-pgnum
--evidence-dir
ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-01/freeze-01/evidence
```

`spec.cwd` is `ROOT`; `timeout_s` is 7200; the evidence path is fresh and under the revision; the environment is exactly the 14 keys below, with no `PG*` or provider keys and `UV_OFFLINE=1`. The wrapper executes `subprocess.run(cmd, cwd=ROOT, env=env, ...)` with the pinned interpreter. No provider/network path is present. The only caveat is N11: the pre-existing-PostgreSQL check uses narrow `pgrep` patterns (`pginstall/bin/postgres`, `v25-m0-pg-`) and can miss a PostgreSQL process started from another path.

The 14 keys, in the exact sorted order used by the spec:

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

### 4.5 Validation — FAIL: B1 and B2

The wrapper's validation code does check:

- `numeric_document(new)` (24,672 deterministic/seed cases, 3 seed profiles, source pins, build evidence, response-artifact digest/count/binding, capability validation);
- `len(new_cases) == 24672`, `cases == G1.cases`, `seed_profiles == G1.seed_profiles`;
- `python == G1.python`, `encoding == G1.encoding`;
- `source_before == source_after == files_identity(ROOT, INPUTS)` with the current 3,289-byte `m1_reference_os.py`;
- exactly the 750-file aggregate delta `['v25/vectors/v6/canonical/pg_numeric.json']`;
- `numeric-result.json` has `status=PASS`, `exit=0`, `cases=24672`, and `vector_sha256 == sha256(TARGET)`.

But two of its equality predicates cannot be true on any fresh run:

- **B1:** `new['pg_profile_sha256'] == g1['pg_profile_sha256']` is impossible because the profile hash contains run-specific temporary paths.
- **B2:** `new['build_identity']['binary']` SHA-256/size equality to G1 is impossible because the debug probe binary embeds run-specific scratch paths.

These are proven in detail in section 5. They force `FREEZE_EQUIVALENCE_FAILED` after a full freeze, which preserves the new target and consumes the one-shot attempt. This is exactly the outcome the package is supposed to avoid.

### 4.6 Stop boundary — PASS

The revision contains no r17h build/qualification, no PREPARE/prefix, no FULL1/FULL2, and no B1 claim. `BUILD-R17H-PACKAGE.py` only writes the spec and request; `FREEZE-R17H.py` only runs `generate_m1.py --freeze-pgnum`. No pin edit, revert, or hot patch exists. The stop-before list in the spec is `['r17h build/qualification', 'r17h PREPARE/prefix', 'FULL1', 'FULL2', 'B1 release']`.

### 4.7 Code correctness — FAIL for B1–B4; non-blocking findings below

I inspected the wrapper's exception/finalize paths, `check_pin()`, `check_allocation()`, `capture_evidence()`, the result writer, the archive move, and the BUILD script. Findings are in sections 5 and 6. I also checked the specific cases called out in the brief:

- **Archive move failure labeling:** B3; `attempt_consumed` is set before the move.
- **Double restore:** No double restore in the normal path. The exception path sets `g1_restored=True` after `private_file_excl(TARGET, g1_raw)`; the final `if not TARGET.exists() ...` then sees the target and does not restore again. If `private_file_excl()` itself fails, that exception is raised inside the `except` handler and is not caught, so no result is written (see N12).
- **Missing restore on `FREEZE_INCOMPLETE`:** Not missing. Lines 315–317 restore G1 when the subprocess returns 0 but leaves no target.
- **`capture_evidence` overwriting checks:** It is called twice; the second call re-reads and overwrites `result['evidence']` and `result['numeric_result']` after `checks['numeric_result_pass']` was computed from the first read. In a fresh private evidence directory the bytes do not change, so this is non-blocking, but it is an avoidable consistency risk (N10).
- **Pin of a missing archive:** `if archive.is_file(): result['archive'] = pin(archive)` is guarded; no missing-file pin occurs.
- **Result write failure:** `write_excl(RESULT_PATH, ...)` is not in a `finally` and has no reservation. If the path is unexpectedly occupied, the exception escapes after the attempt may have been consumed (N12).
- **Allocation/review pin comparisons:** Present and correct for SHA-256/size; mode is not compared (N1); the review marker is substring-only (N2); the `pins == spec.inputs` shape is stricter than the request exposes (N4).

### 4.8 Read-only check — PASS

The exact check above exited 0, produced `PACKAGE_CHECK_PASS`, created no side files, and left G1 at 111,716,756 / `b174de1d…`. It did not create the archive, `freeze-01`, result, stdout, stderr, or allocation, and it did not modify G1.

### 4.9 Spec/request pins vs actual files — PASS

The spec's wrapper pin equals the actual wrapper hash; the request's spec pin equals the actual spec hash; all request pins match actual bytes. This part is sound. It does not rescue B1/B2, which are semantic validation defects, not pin defects.

## 5. Blocking findings and exact fixes

### B1 — `pg_profile_sha256` equality cannot hold on a fresh run

The wrapper compares the new document's `pg_profile_sha256` to G1's value at lines 265 and 302. G1's value is:

```text
7eb98386f14d510d1d9a992e2e35c39a17dfbfd933e60075e580c0307f89f998
```

I extracted G1's `reference_capabilities.python.fixture_processes` row with `scope = reference_child` and recomputed the hash. It is exactly the hash of this 384-byte profile:

```text
(version 1)
(allow default)
(deny network*)
(allow network-outbound (remote unix-socket (literal "/private/var/folders/s7/nqsvqzc17pz9bh_71pfc2nv40000gn/T/v25-m0-pg-66rmaqqm/pgdata/.s.PGSQL.5432")))
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "/private/var/folders/s7/nqsvqzc17pz9bh_71pfc2nv40000gn/T/v25-p0-numeric-bj37cci7/target/debug/v25-p0-pgnum-probe"))
```

The profile contains two run-specific temporary paths: the fixture's Unix socket under `v25-m0-pg-…` and the probe binary under `v25-p0-numeric-…`.

The fresh run cannot reuse those paths:

- `v25/harness/fixture.py:53` uses `tempfile.mkdtemp(prefix='v25-m0-pg-')`.
- `v25/harness/m1_pgnum_probe.py:53–64` uses `tempfile.TemporaryDirectory(prefix='v25-p0-numeric-')`; `build_probe()` builds `scratch/probe`, and `CARGO_TARGET_DIR` is `scratch/target`.
- `generate_m1.py:205` sets `guard_profile = probe.profile_sha256`.
- `m1_pgnum_probe.py:150–156` builds the profile with `guarded_command([binary], env, [socket])`, appends `(deny process-fork)`, and hashes `argv[2]` again after `ReferenceAudit` rewrites it with the probe's allow-exec literal.

With `TMPDIR=/tmp` in the spec, a fresh profile uses `/tmp/v25-m0-pg-<random>/…` and `/tmp/v25-p0-numeric-<random>/…`. A simulated profile with `/tmp/v25-m0-pg-abcdefgh/pgdata/.s.PGSQL.5432` and `/tmp/v25-p0-numeric-abcdefgh/target/debug/v25-p0-pgnum-probe` hashes to:

```text
0bf9b47d15e5b1ca43f6286e994a8fc134db407d076026ff805c279261af4858
```

That is not G1's hash. The new profile hash is necessarily different on every run. `pg_profile_equal_g1` is structurally unsatisfiable, so `FREEZE_SUCCEEDED` is unreachable.

Exact fix:

1. Do not compare the raw `pg_profile_sha256` to G1.
2. Parse the fresh `reference_child` profile and normalize the two run-specific literals (the Unix-socket literal and the probe-binary literal) to stable placeholders. Compare the normalized policy rule set to G1's normalized rule set. The stable rules that matter are `(version 1)`, `(allow default)`, `(deny network*)`, the local/remote Unix-socket allowance, `(deny process-fork)`, `(deny process-exec)`, and the set of permitted image rules (with basenames or stable paths).
3. Update the spec's `expected.pg_profile_equal_g1` semantics (or replace it with `pg_profile_policy_equal_g1`) and regenerate the spec/request pins.
4. Re-review the new revision. Do not hot-patch the current pinned spec or wrapper.

### B2 — `build_binary_equal_g1` cannot hold on a fresh run

The wrapper compares the new `build_identity.binary.sha256`/`size` to G1 at lines 266–269. G1's binary is:

```text
sha256 852efbc6d62301219e146f6bee03eee292cde7592859b054a9e117e7c07bb4c1
size   5249648
```

I read that artifact. It contains the original run-specific scratch paths, including:

```text
offset 2172946: first embedded .../v25-p0-numeric-bj37cci7/... path (cargo registry source)
offset 5153948: .../v25-p0-numeric-bj37cci7/probe/src/main.rs
offset 5154093: .../v25-p0-numeric-bj37cci7/target/debug
```

The new build cannot reuse those paths:

- `m1_pgnum_probe.py:53–64` copies the probe sources into a fresh `TemporaryDirectory(prefix='v25-p0-numeric-')`.
- `m1_pgnum_probe.py:125` reads `scratch/'target/debug/v25-p0-pgnum-probe'`.
- The build environment at `m1_pgnum_probe.py:75–78` sets `CARGO_HOME`, `CARGO_TARGET_DIR`, `RUSTUP_AUTO_INSTALL`, `RUSTUP_TOOLCHAIN`, `RUSTC`, `CARGO_NET_OFFLINE`, and `CARGO_INCREMENTAL`; it does not set `RUSTFLAGS`, does not pass `--remap-path-prefix`, and does not strip debug info.
- The probe `Cargo.toml` has no `[profile]` stripping/remap settings.

The debug binary therefore embeds the new random `scratch/probe/src/main.rs` and `scratch/target/debug/...` paths. Even if all other bytes were identical, the embedded path strings differ, so the SHA-256 differs (and the size may differ when the path lengths differ). `build_binary_equal_g1` is structurally unsatisfiable, and it independently forces `FREEZE_EQUIVALENCE_FAILED`.

Exact fix:

1. Do not require byte equality of the fresh probe binary to G1. Record the fresh binary's size/hash as run-specific evidence, require the build commands to exit 0, require the probe source/toolchain pins to match, and rely on the 24,672 case outputs plus seed profiles for functional equivalence.
2. Alternatively, if byte identity is mandatory for a future contract, add deterministic path remapping to `build_probe()` (for example, a fixed `--remap-path-prefix=<scratch>=/fixed/v25-probe` plus a fixed target directory and `CARGO_INCREMENTAL=0`) and rebuild the baseline under that remap. The current G1 was built with a random `v25-p0-numeric-bj37cci7` path, so no fresh build can match the current G1 bytes.
3. Update the spec's `expected.build_binary_equal_g1` and regenerate/re-review. Do not relax the check silently in a hot patch.

### B3 — `attempt_consumed` is set before the attempt starts

`FREEZE-R17H.py:215` initializes:

```python
'attempt_consumed': True,
```

This happens before `archive.parent.mkdir()` (line 184) and `os.replace(TARGET, archive)` (line 225). If either fails, G1 remains in place, no freeze ran, and the attempt was not started, but the result claims it was consumed and `retry_authorized` is false. The package's own docstring and failure policy say that moving G1 into the archive starts the attempt. A root reading the result would treat the one-shot as burned without a freeze.

Exact fix:

1. Initialize `result['attempt_consumed'] = False`.
2. After `os.replace()` succeeds and `require(not TARGET.exists(), 'target_not_archived')` passes, set a local `attempt_started = True` and `result['attempt_consumed'] = True`.
3. If `archive.parent.mkdir()` or `os.replace()` fails, remove an empty `g1-archive` directory, leave G1 untouched, and return a distinct `FREEZE_NOT_STARTED` result/exit status with `attempt_consumed = False`. Do not write a consumed-attempt result.
4. Ensure the `g1_archive_exists` precondition does not block a genuine pre-attempt retry after such a failure.

This changes the wrapper pin, so it requires a new spec/request/review, not a hot patch.

### B4 — Malformed evidence can suppress the result artifact

`capture_evidence()` at lines 145–152 does:

```python
nr = evidence / 'numeric-result.json'
if nr.is_file():
    result['numeric_result'] = json.loads(nr.read_bytes())
```

There is no `try` around `json.loads`. The function is called at line 246 inside the main `try`, and again at line 322 after the `try`/`except`. A malformed or truncated `numeric-result.json`:

1. raises in the line-246 call; the `except BaseException` sets `FREEZE_VALIDATION_FAILED` and preserves the new target;
2. raises again in the line-322 call, now outside any handler;
3. prevents `write_excl(RESULT_PATH, ...)` at line 327 and prevents the final status JSON.

The target and archive are preserved, but the durable result that explains the failure is missing. That violates the one-shot evidence contract and makes the preserved target hard to adjudicate.

Exact fix:

1. Make `capture_evidence()` non-raising: read and pin `numeric-result.json` bytes, then attempt `json.loads` in a `try`; on failure record a stable parse error (for example `{'parse_error': 'numeric_result_invalid', 'sha256': ..., 'size': ...}`) and continue.
2. Capture evidence once into local pinned bytes and validate from that capture; do not re-read and overwrite `result['numeric_result']` after `checks` are computed (N10).
3. Put the final result write in a `try/finally` that cannot be skipped by an evidence parse failure. If the result path must be exclusive, reserve it with `O_EXCL` before the archive move so the write cannot fail after the attempt has started (N12).
4. Ensure `FREEZE_VALIDATION_FAILED`, `FREEZE_EQUIVALENCE_FAILED`, and `FREEZE_INCOMPLETE` all write a result.

## 6. Non-blocking findings and exact fixes

### N1 — `check_pin()` ignores the pinned mode

`check_pin()` (lines 73–76) compares only SHA-256 and size. The spec/request pins include `mode`; G1 is 0600, inputs 0600/0644. A mode drift would pass preconditions. `check_allocation()` likewise compares only SHA-256/size for review/spec/wrapper. Fix: compare `actual['mode'] == expected['mode']` in `check_pin()` and in the allocation pin comparisons. This is defense-in-depth, not a cause of the rejection.

### N2 — Review verdict check is substring-only

`check_allocation()` at line 132 uses a substring containment test for the acceptance literal. A document that begins with a rejection and quotes the acceptance literal elsewhere would satisfy it. Fix: require the first non-whitespace bytes (or first line) to equal the acceptance marker exactly; reject a document that starts with the rejection marker. This review deliberately contains no acceptance literal, so it cannot satisfy the current check even by accident.

### N3 — No preflight of the 750 current files

`check_preconditions()` verifies the baseline aggregate and the pinned G1/reference_os/generator/probe/`INPUTS-BEFORE` files, but it does not hash all 35 numeric `INPUTS` and does not check that the 750 current files still match `INPUTS-BEFORE` except G1. The post-freeze validation does check the 35 `INPUTS`, but only after the attempt. I verified all 750 match today, so this is not an immediate blocker, but an unrelated edit would only be discovered after the attempt. Fix: before `os.replace`, compute `files_identity(ROOT, [r['path'] for r in old])` and require the delta against `old` to be empty (G1 is still the pinned old target at that point). This avoids consuming the attempt on unrelated drift.

### N4 — The allocation `pins` shape is not exposed by the request

The wrapper requires `alloc['pins'] == spec['inputs']` (line 141), an exact dictionary containing `reference_os`, `g1`, `generate_m1`, `m1_pgnum_probe`, `inputs_before`, `source_aggregate`, `source_count`, and `environment_keys`, including modes. The request's `pins` object only has `spec`, `wrapper`, `g1`, `reference_os`, `source_aggregate`, and `inputs_before`, and its shape is different. A root that copies the request pins literally gets `allocation_input_pins`. Fix: include a complete allocation template in the request/spec, or change the wrapper to compare the overlapping request pins and separately validate `spec.inputs`. This is an operational handoff defect, not a G1/PG safety defect.

### N5 — `--check` does not verify the wrapper self pin or the spec's canonical fields

`check_preconditions()` checks the inputs/G1/generator/probe/INPUTS-BEFORE pins, but not `spec['wrapper']`; `--check` can therefore return `PACKAGE_CHECK_PASS` after the wrapper changed, as long as the spec pin did not. Execution's `check_allocation()` does check the wrapper, so this is not a bypass of the execution gate. The wrapper also ignores `spec['cwd']`, `spec['result']`, `spec['stdout']`, `spec['stderr']`, `spec['review']`, and `spec['command']` when deciding where to write/run; it uses module constants and `spec['command']`. The current spec values are correct, but a pinned spec with wrong values would not be enforced. Fix: add `check_pin('wrapper', SELF, spec['wrapper'])` and assert the canonical paths/command/cwd before the allocation gate.

### N6 — Archive move is not exclusive

Preconditions check that the archive does not exist, but `os.replace(TARGET, archive)` will overwrite a file created in the race window. The revision directory is 0700 and the operation is operator-controlled, so this is low risk. Fix: use an exclusive move (`os.link` + unlink, `renameat2(RENAME_NOREPLACE)`, or an `O_EXCL` placeholder with a recheck) so an archive created after the precondition cannot be overwritten.

### N7 — `owner-home` creation follows symlinks

`main()` uses `home.mkdir(mode=0o700, exist_ok=True)` and the same for `cache`, `config`, and `data` (lines 179–182). `check_preconditions()` only checks `home.parent == REV`; it does not reject an existing symlink at `owner-home` or a child. In the private revision directory this is low risk, but a symlink could redirect HOME/XDG writes. Fix: require `not home.is_symlink()` and create the directories through a no-symlink helper (or `private_dir()`), then verify each component.

### N8 — Limited exception handling around spec parsing

`main()` catches only `ContractError` and `FileNotFoundError` around `check_preconditions()`. A malformed spec, a missing key, a wrong type, or a permission error can produce a traceback rather than a clean `PRECONDITION_FAILED`. Fix: wrap `json.loads(SPEC_PATH.read_bytes())` and `check_preconditions()` in a handler for `(ContractError, OSError, ValueError, KeyError, TypeError)` and return a stable status. This does not affect the current valid bytes.

### N9 — `check_allocation()` does not check allocation revision/created-at

It checks the opportunity and the pin dictionary, but not `alloc['revision']` or that the allocation was created after the reviewed spec/review. Root controls the allocation, so this is governance hardening. Fix: require `alloc['revision'] == spec['revision']` and a `created_at` not earlier than the review/spec timestamps, if the allocation schema records them.

### N10 — `capture_evidence()` is called twice and overwrites validated data

The line-246 capture is used to compute `numeric_result_pass`; the line-322 capture re-reads the same names and overwrites `result['evidence']` and `result['numeric_result']`. In fresh private evidence the bytes should not change, but the result can describe later bytes than the ones used for the checks. Fix: capture once, keep pinned bytes plus parsed values, validate from that capture, and write the same capture in the result.

### N11 — Pre-existing PostgreSQL check is narrow

`check_preconditions()` runs `pgrep -fl 'pginstall/bin/postgres'` and `pgrep -fl 'v25-m0-pg-'`. A PostgreSQL server started from another path (for example a Homebrew or system installation) would not match. The freeze itself starts a private fixture, so a stray server is unlikely to corrupt it, but the "no PG pre-existing" precondition is not complete. Fix: add a bounded check for `postgres`/`pg_ctl` processes that are not the known fixture, or document the narrower scope.

### N12 — Result write has no reservation/fallback

`write_excl(RESULT_PATH, ...)` at line 327 is after all exception handling. If the result path is occupied by a race, or the write fails, the exception escapes after the attempt may have been consumed. Fix: reserve the result path with `O_EXCL` before the archive move (or before the subprocess) and write through the reserved descriptor in the finalizer; if reservation fails, stop before consuming the attempt.

### N13 — `BUILD-R17H-PACKAGE.py` uses `assert` for critical invariants

The 750-count, aggregate, and 14-key checks at lines 59–69 use `assert`. Running the build with `-O` would skip them. The wrapper rechecks most of these, so this is not a current safety hole, but the build should use explicit `require`/`raise` for invariants. Fix: replace the asserts with explicit checks that raise a stable error.

## 7. What passes

- The four package files exist and are byte-pinned as declared.
- The spec, wrapper, and request pins all match actual bytes; the request's spec pin and the spec's wrapper pin are correct.
- G1 is 111,716,756 / `b174de1d…`, mode 0600, not a symlink; the 750-file aggregate is `23eab867…`; all 750 current files match the baseline today.
- The 35 numeric inputs match G1 except the intended `m1_reference_os.py` 3,289-byte change; the B1 provenance diff is what the context says it is.
- G1 has 24,672 cases, 3 seed profiles, Python 3.12.11, UTF-8, and the expected binary pin.
- The spec command, cwd, 14-key environment, timeout 7200, and fresh evidence path are correct.
- `BUILD-R17H-PACKAGE.py` is not self-authorizing; the request is `AWAITING_ROOT_AUTHORIZATION`; no allocation or PG is created by the build.
- The mandated `--check` exits 0, prints `PACKAGE_CHECK_PASS`, creates no side files, and leaves G1 unchanged.
- The stop boundary is intact: no r17h build/qualification, no PREPARE/prefix, no FULL1/FULL2, no B1 claim.
- The `FREEZE_INCOMPLETE` restore path is present; no missing restore was found.

## 8. Verdict

**REJECTED.** The package must not be executed. B1 and B2 guarantee that a full `generate_m1.py --freeze-pgnum` run will produce a valid new target and then be marked `FREEZE_EQUIVALENCE_FAILED`, consuming the one-shot attempt for a validation predicate that can never be true. B3 and B4 additionally make the one-shot ledger and result artifact unreliable on failure paths.

Required next steps:

1. Do not create `ROOT-NUMERIC-R17H-ALLOCATION.json`; do not run `FREEZE-R17H.py` without `--check`; do not archive G1.
2. Fix B1/B2 in a new wrapper/spec revision: normalize the run-specific profile literals and stop requiring byte equality of the fresh debug binary to G1, or establish a new reproducibly-built baseline. Update the spec's expected booleans and regenerate the request pins.
3. Fix B3/B4: attempt accounting after a successful archive move, non-raising evidence capture, and a guaranteed result write.
4. Fix the non-blocking findings, at minimum N1 (mode pins), N2 (verdict prefix), N3 (750-file preflight), N4 (allocation template), and N12 (result reservation).
5. Issue a new revision and root allocation request, re-run the exact `--check`, and obtain a new independent review. Do not hot-patch this pinned package.

No PostgreSQL was started or contacted. No root allocation, G1 archive, prefix, FULL1, or FULL2 was created. G1 remains `b174de1d…` / 111,716,756 bytes. The aggregate remains `23eab867…`.
