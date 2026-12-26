# V29 G6 preflight G6-P0-D report — Rust guest preflight

- **Task:** G6-P0-D — Rust guest preflight
- **Baseline HEAD:** start `3b81981520a0caef444114a231864ca18797c013` (matches `v29/.scratch/g6-preflight/_shared/baseline.json` `source_head`); the task-book header still names `2e1b2da1` (an ancestor, stale relative to the shared baseline). During this lane HEAD advanced to `d8348ead009755a6846e793f8f506ab2717720f9` (`v29: research WASI 0.3 multilingual plugin harness`); that commit adds one plan document only and leaves `v29/wasm/pgagent_wasm` unchanged.
- **Verdict:** **GO** (Rust guest preflight exit conditions met; this is not a G6 formal gate GO, not a G6/G7 production implementation, and not a G5 production activation)
- **Scope / non-scope:** Build the `preflight-step-v1` Rust guest from source with an independent toolchain, prove zero-import / WASI-off / resolved-surface / declaration compliance, run the real G5 admission / approval / build-attestation / CAS / public `execute_step` / receipt path on a disposable PostgreSQL 18.4 scratch cluster, perform two clean builds, and backfill the G6-P0-E golden and ABI-negative corpora. Not in scope: G6 formal `v29/wasm/languages/**` or `v29/wasm/vectors/**` production files, G7 host world/capabilities, G5 production activation, shared `pgembed` prefix writes, owner/signoff artifacts, commit/push, or real provider calls.
- **Toolchain (exact versions + integrity):** see §1.
- **Commands and exit codes:** see §2; every required command exited 0.
- **Evidence counts / digests:** see §3; main run 92/92 checks pass; E ABI backfill 18/18 checks pass.
- **Real G5 admission/approval/execute_step/receipt results:** see §4; real G5 admission and approval committed, 26 step receipts (5 main `ok`, 1 main `denied`, 1 main `trap`, 19 E golden `ok`).
- **Two clean build results:** see §5; both rounds exit 0 and produce byte-identical raw and declared artifacts.
- **Resource limits observed:** see §6; all G5 §1.4 limits satisfied, no limit relaxed; the G5 1 MiB CBOR envelope cap is the binding public-path input limit.
- **Remaining blockers / decisions:** see §8.
- **Protected paths touched:** **none.** Writes were limited to `v29/.scratch/g6-preflight/rust/**` and this report. `git diff --name-only HEAD` was empty; the protected-path diff was empty; the shared `pgembed` prefix contains no `pgagent_wasm*` files; no commit or push was performed.
- **Recommendation for G6 formal implementation:** see §9.

---

## 1. Toolchain

### 1.1 Guest toolchain (independent of the G5 host)

| Item | Value | Evidence |
|---|---|---|
| Rust | `1.96.0` — `rustc 1.96.0 (ac68faa20 2026-05-25)` | `rustc +1.96.0 --version` exit 0 |
| Cargo | `1.96.0` — `cargo 1.96.0 (30a34c682 2026-05-25)` | `cargo +1.96.0 --version` exit 0 |
| Target | `wasm32-wasip2` installed for 1.96.0 (`aarch64-apple-darwin`, `wasm32-wasip2`) | `rustup target list --installed --toolchain 1.96.0` exit 0 |
| Default toolchain not used | `rustc 1.102.0-nightly (c82ce1563 2026-11-27)` | recorded only; every guest command used `+1.96.0` / `RUSTUP_TOOLCHAIN=1.96.0` |
| wasm-tools | `wasm-tools 1.263.0`, `/opt/homebrew/bin/wasm-tools`, SHA-256 `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` | `wasm-tools --version` exit 0 |
| wit-bindgen | `=0.64.1`, `default-features = false`, features `["macros", "realloc"]` | `guest/Cargo.toml`, `guest/Cargo.lock` |
| Cargo.lock | 33 packages (32 dependencies + root), SHA-256 `f0834e4d1fbd8d04a773a830b70462c4142de16ac9216a3503533d53f6aaba35` | `guest/Cargo.lock` |
| Vendor | 32 dependency directories, all with `.cargo-checksum.json`; copied from the W1 S4 lane's local rsproxy cache vendor tree; no network | `guest/vendor/` |
| Guest source hashes | `Cargo.toml` `547ad23ecc9dbe4d2c38518410f29adc5f7dcdaaefd37c1a15553e48860a6a90`; `src/lib.rs` `1d985f36de2237a25bb2c513efbb39978184544d2bdde62849607b3711eb9d7a`; WIT `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90`; `.cargo/config.toml` `77e9219c27274120197571fd165cbe4121963b5ad3bc0b20b383c86ef0ce6c2b` | `runs/run-20261226-1/summary.json` |
| Global cargo config | not modified | no writes outside the lane |
| Network | none used by this lane; target was already installed; all Cargo commands used `--offline --locked` with the lane-local vendor tree | build logs and command records |

The guest is `no_std + alloc + core`: a bounded per-instance bump allocator,
canonical `cabi_realloc`, `memcmp`, and a panic handler that reaches
`core::arch::wasm32::unreachable()`. There is no std/WASI runtime dependency.
Rust 1.96.0's `wasm-component-ld` emits the component directly;
`component embed`/`component new` and `cargo-component` were not used or
required.

### 1.2 G5 host toolchain (unchanged; used only as the harness)

| Item | Value |
|---|---|
| Host Rust | `1.99.1` — `rustc 1.99.1 (58cf8f9c3 2026-10-13)` |
| cargo-pgrx / pgrx | `0.20.1` / `=0.20.1` |
| Wasmtime | `=44.0.0` (runtime, cranelift, component-model) |
| PostgreSQL | `18.4` (`server_version_num = 180004`) |
| Parser coordinate | `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0` |
| Resolver | pinned `v29-dig-surface-resolver`, SHA-256 `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| G5 host library | built from G5 source with `cargo +1.99.1 build --release --offline --locked --no-default-features --features pg18` into lane-local `harness/host-target`; exit 0; `libpgagent_wasm.dylib` SHA-256 `bce8ad1156396a34b23c76647dd275f31549bb2552af926ff9853019228749f7`, 13,347,632 bytes |
| cwasm helper | lane-local helper including the G5 `src/runtime.rs`; `wasmtime =44.0.0`; `cargo +1.99.1 build --release --offline --locked` exit 0; SHA-256 `ab4835df2af072ba5ae258fae2710d7c60e0d3f0127e5fb0546866da0847182d`, 12,531,312 bytes |
| G5 host source | unchanged: `git diff 3b819815..d8348ead -- v29/wasm/pgagent_wasm` is empty |

The host library and cwasm helper were built once into lane-local target
directories. The guest toolchain is independent of the host pins: the guest
uses Rust 1.96.0 / wit-bindgen 0.64.1 / wasm-tools 1.263.0, while the G5 host
remains Rust 1.99.1 / pgrx 0.20.1 / Wasmtime 44.0.0.

---

## 2. Commands and exit codes

All commands were run from `/Users/wxl/Projects/pg-agent` unless noted. Full
command records are in `runs/run-20261226-1/summary.json` and
`runs/abi-20261226-1/summary.json`; the compact machine-readable record is
`toolchain.lock`.

| Command | Exit |
|---|---:|
| `git rev-parse HEAD` (lane start) | 0 (`3b81981520a0caef444114a231864ca18797c013`) |
| `rustc +1.96.0 --version` | 0 |
| `cargo +1.96.0 --version` | 0 |
| `rustup target list --installed --toolchain 1.96.0` | 0 (`aarch64-apple-darwin`, `wasm32-wasip2`) |
| `rustc --version` (default, not used) | 0 (`1.102.0-nightly`) |
| `rustc +1.99.1 --version` / `cargo +1.99.1 --version` | 0 / 0 |
| `wasm-tools --version` | 0 (`1.263.0`) |
| `/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config --version` | 0 (`PostgreSQL 18.4`) |
| Host build: `cargo +1.99.1 build --release --offline --locked --no-default-features --features pg18` (cwd `v29/wasm/pgagent_wasm`, lane-local `CARGO_TARGET_DIR`, `RUSTFLAGS=-Clink-arg=-Wl,-undefined,dynamic_lookup`, `PGRX_PG_CONFIG_PATH` = PG 18.4, `CLANG_NO_DEFAULT_CONFIG=1`) | 0 |
| Helper build: `cargo +1.99.1 build --release --offline --locked` (cwd `harness/cwasm-helper`, lane-local `CARGO_TARGET_DIR`) | 0 |
| `uv run --frozen python v29/.scratch/g6-preflight/rust/runner/run.py --run-id run-20261226-1` | 0 |
| Guest build round 1: `cargo +1.96.0 build --target wasm32-wasip2 --release --offline --locked` (cwd `guest`, `CARGO_TARGET_DIR=runs/run-20261226-1/target-round-1`) | 0 |
| Guest build round 2: same command with `CARGO_TARGET_DIR=runs/run-20261226-1/target-round-2` | 0 |
| `wasm-tools validate` on round-1 and round-2 declared artifacts | 0 / 0 |
| `wasm-tools component targets wit/fiber-core.wit --world fiber` on round-1 and round-2 declared artifacts | 0 / 0 |
| `wasm-tools component wit` on round-1 and round-2 declared artifacts | 0 / 0 |
| `wasm-tools print` on round-1 and round-2 declared artifacts | 0 / 0 |
| cwasm precompile: `harness/cwasm-helper-target/release/wp4_cwasm artifact-round-1.wasm component.cwasm` | 0 |
| `uv run --frozen python v29/.scratch/g6-preflight/rust/runner/run_e_abi.py --run-id abi-20261226-1` | 0 |
| `uv run --frozen python v29/.scratch/g6-preflight/rust/runner/write_lock.py --main-run run-20261226-1 --abi-run abi-20261226-1` | 0 |
| `python3` WASI-string probe on `artifact-round-1.wasm` | 0 |

The guest build environment was `RUSTUP_TOOLCHAIN=1.96.0`,
`CARGO_NET_OFFLINE=true`, `CARGO_INCREMENTAL=0`, and a fresh per-round
`CARGO_TARGET_DIR`. No `rustup target add` was run because the target was
already installed.

---

## 3. Evidence counts and digests

### 3.1 Component and artifact

| Item | Value |
|---|---|
| Raw component (from Cargo, before declaration) | 4,478 bytes, SHA-256 `403e7422ea48ac58514cb47078aa14897e7e8bfcb1147462dd81c01082653736` |
| Declared artifact (after `pgagent:component` custom section) | 4,735 bytes, SHA-256 `af3c031d8fb16f3798c44fa8d3a57d0434c10d90131ac988639454cd484c734f` |
| `artifact_digest` (G5 admission identity) | `af3c031d8fb16f3798c44fa8d3a57d0434c10d90131ac988639454cd484c734f` |
| ABI coordinate | `pgagent:fiber-core@1.0.0#fiber` |
| Resolved surface digest | `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334` (matches expected contract) |
| Surface canonical payload | 182 bytes, SHA-256 `6f98b7404a875509c79b35393cd8211d6eb7dddf8db74b0ae11f9944bc05b7a4` |
| Top-level imports | 0 records |
| Top-level export sections | 1 record (`step`) |
| Declaration custom section | 1 × `pgagent:component`; declaration JSON is canonical |
| `wasm-tools component wit` | `package root:component; world root { export step: func(input: list<u8>) -> result<list<u8>, string>; }` — no imports |
| WASI | off: no WASI imports, no `wasi` string in the artifact, G5 runtime manifest `engine.wasi = "off"`; `runs/run-20261226-1/wasi-string-check.txt` |
| `wasm-tools print` declarations | memory 17 pages; table 2 elements; no component import |
| `wasm-tools validate` / `component targets` | exit 0 / exit 0 |

### 3.2 Run and report digests

| Evidence | SHA-256 |
|---|---|
| `runs/run-20261226-1/summary.json` | `b9475ba28741ef21cd5a025b9d7158f7674e354c06cd5684dae334dc4b818a9b` |
| `runs/abi-20261226-1/summary.json` | `1f2ed0d5ab55eacf1cb027e1311b4557594fb4d71eef11b4c984d62647f2d8ab` |
| `harness/build-evidence.json` | `1b2eef86b085b02a918d48b07b7c55ee07325176c73bd317cf9ec6cca49ec661` |
| `toolchain.lock` | `329b0c072218cb92f1042e8cce980479f502741e02fac7561d45848e7900c0d7` |
| E corpus `golden.json` (snapshot) | `fc12881a78d246c962314d6038ea4b6b1960672f745206051b83994f2aea0096` |
| E corpus `abi-negative.json` (snapshot) | `2954218877f96b90bdf14d2b3e454203096652198a12bbb3e3146ddb5db90ed5` |
| E corpus `validation.json` (snapshot) | `1aa964e66c009955ff2ce57fe1880bd54292323d232938c34a37cee056ceda14` |
| E corpus `manifest.json` (snapshot) | `0b2f50a4f649b622e96fb9a1010a12702c3085797d78d985f48036e0b6918f55` |
| E corpus `build-manifest.json` (snapshot) | `ef29942e7a51cac62921da70f990e1077dfd5c78c063b99704c893bd64784b87` |
| E report `docs/reviews/v29-g6-preflight-vectors-report.md` | `af68f8fd5aa76adc6b85b5ccc61930c8be3571daae882808c53567078ffc9226` |

The E corpus snapshot was taken from
`v29/.scratch/g6-preflight/vectors` into `runs/run-20261226-1/e-corpus`
(64 files, 3,788,839 bytes) and `runs/abi-20261226-1/e-corpus`; the snapshot
is the evidence input. It matches the final E report digests.

---

## 4. Real G5 admission / approval / build-attestation / CAS / execute_step / receipt

### 4.1 Scratch environment and trust chain

- Disposable PostgreSQL 18.4 scratch cluster created by
  `v29.migrations.ScratchCluster`; server `18.4`, `server_version_num = 180004`.
- G5 profile applied: `[1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]`.
- Expected contract registered (`disposition = committed`).
- Real `pgagent_wasm.artifact_admit` via loader role:
  - response `disposition = committed`, `admission_id = b7a0119d-19bd-5512-b89b-273d76f7ea2c`
  - expected `admission_id` recomputed from context + artifact digest + contract:
    same.
- Real `v29_cordis.wasm_artifact_approve_for_execution` via loader role:
  - `disposition = committed`, `approval_id = 6e080697-cad4-5a28-a085-e55952104fd7`, `grant_seq = 1`
  - logical artifact `d12c9dd2-41c2-5e49-916b-fffac22843dc`, builder `builder.v1`,
    policy `ab…ab`, version `v1`.
- Build/attestation rows:
  - `build_id = b29e6933-3319-501f-8bcf-b6a9ac9ec37a`
  - `attestation_id = b399a924-0f7a-52dd-8a6f-3a7d57705a1a`
  - engine fingerprint `36389dc81e7130f04b67baee5af0e83d62a995d524347f9c468727ee33c1f602`
  - compiler options digest `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f`
  - cwasm SHA-256 `9de07a57c493c9ab601189d02961e0435b8bdd50847ef7d5060f76e4d0d96855`
  - CAS artifact and CAS cwasm digests matched their files.
- **Harness note:** G5 currently has no public build/attestation producer API.
  The `artifact_build` and `artifact_build_attestation` rows were inserted with
  the same direct SQL harness used by `test_g5_executor_budget.py` and
  `test_g5_executor_trust_chain.py`; the G5 trust chain then consumed them
  through the real public `execute_step` path. This is a preflight harness
  boundary, not a G6 production build pipeline.
- `v29_cordis.requests` remained `0 -> 0`; cleanup proof passed.

### 4.2 Public `pgagent_wasm.execute_step` cases

Envelope budget: depth 1, fuel 1,000,000,000, memory 16 MiB, table 1,024,
input/output 1 MiB unless the case overrides a field. `preflight-step-v1` is
`step(input) = Ok(input || b":g6")`.

| Case | Input bytes | Public result | Receipt | Fuel consumed |
|---|---:|---|---|---:|
| `empty` | 0 | `ok`, output `b":g6"` (3 bytes) | `ok` | 321 |
| `v29` | 3 | `ok`, output `b"v29:g6"` (6 bytes) | `ok` | 392 |
| `preflight-step-v1` | 17 | `ok`, output `preflight-step-v1:g6` (20 bytes) | `ok` | 392 |
| `binary-256` | 256 | `ok`, output `bytes(range(256)) || b":g6"` (259 bytes) | `ok` | 392 |
| `max-envelope-input` | 1,048,309 | `ok`, output 1,048,312 bytes | `ok` | 413 |
| `over-envelope-input` | 1,048,310 | public `executor_unwired`; native `malformed_envelope` | none | — |
| `output-budget-3` | 4 | public `denied`, `output_too_large`, entered 1 | `denied` | 392 |
| `input-budget-4` | 8 | public `executor_unwired`; native `input_too_large` | none | — |
| `depth-2` | 4 | public `executor_unwired`; native `depth_exceeded` | none | — |
| `fuel-1` | 3 | public `trap`, `fuel_exhausted`, entered 1 | `trap` | 1 |

All 7 main-case receipts matched their input/output commitments, ABI
coordinate, build/attestation/approval identities, fuel limit, and outcome.
The 19 successful E golden executions also wrote `ok` receipts; the one
envelope-blocked golden case wrote no receipt. Total step receipts: **26**.

The public `execute_step` masks trust-chain denials (no `outcome` in the
native response) to `executor_unwired`; native `_execute_step_native`
diagnostics in the lane returned the exact `malformed_envelope`,
`input_too_large`, and `depth_exceeded` reasons. Guest-entering traps and
denials pass through with `outcome = trap` / `denied`.

### 4.3 E golden corpus backfill

- Snapshot: final E corpus at `v29/.scratch/g6-preflight/vectors` (digests in
  §3.2); E report verdict GO for the corpus deliverable only.
- **16 cases, 20 executions** (two repeat cases with `repeat_count = 3`).
- **19/20** executions passed through public `execute_step` with `ok` and
  output equal to `input || b":g6"`; all input/output lengths and SHA-256
  values matched the corpus.
- **1/20** case, `GOLD-BOUNDARY-1048573-01` (input 1,048,573 bytes, expected
  output 1,048,576 bytes), is blocked by the G5 public CBOR envelope cap
  (1 MiB): public `executor_unwired`, native `malformed_envelope`, no receipt.
  The E report documents the same envelope interaction. This is not a Rust
  guest semantic mismatch; the guest output ceiling itself is 1 MiB.
- `e_golden.all_match = true`, `repeat_consistent = true`.

### 4.4 E ABI-negative corpus backfill

Run `abi-20261226-1` against the same final E corpus snapshot:

- **43 component-input negative cases + 2 controls = 45/45** match the E
  expected G5 outcomes using Python `admission.inspect`, the pinned resolver
  CLI, and real SQL `artifact_admit`:
  - 45/45 Python admission matches;
  - 45/45 resolver matches;
  - 45/45 real SQL admission matches.
- **11 runtime execution-request cases** were executed through the real G5
  public `execute_step` (native diagnostics only when public was masked):
  - 10/11 exact `reason_code` + `entered` matches to the E G6 expectation;
  - 1/11 classification note: `NEG-RETURN-AREA-POINTER-01` — G5
    `firewall::classify_trap` maps the out-of-bounds canonical result pointer
    trap to `memory_exceeded`; E expects `trap`. The guest did trap (outcome
    `trap`, entered 1, receipt written);
  - 3/11 trust-chain refusals (`input_too_large`, `malformed_envelope`,
    `depth_exceeded`) are public-masked to `executor_unwired`; native
    `_execute_step_native` returns the exact reason and writes no receipt;
  - 8 runtime receipts were written (7 trap receipts plus 1 denied output receipt).
- G5 admission API shape note: `not_a_component` components return
  `disposition = refused` with `reason_code = not_a_component`, while other
  admission rejections return `disposition = committed` with `reason_code`
  and `rejection_id`. The E expected rejection reason still matches.
- G5 UTF-16 gap (from the E report) is confirmed: the UTF-16
  string-encoding component is accepted by admission and the resolver with the
  same surface digest as UTF-8. This is a G6 resolver requirement, not a Rust
  guest issue.
- Totals: 16 admitted components, 33 admission rejections, 7 executable
  components, 8 receipts, `v29_cordis.requests` `0 -> 0`, cleanup proof
  passed.
- ABI backfill verdict: **GO** with the one G5 reason-classification note
  recorded above.

---

## 5. Two clean build results

Both rounds used the same `guest/` source, `Cargo.lock`, vendor tree, and
`--release --offline --locked` command, but separate, previously nonexistent
`CARGO_TARGET_DIR` paths.

| Round | Target directory | Build exit | Raw component bytes / SHA-256 | Declared artifact bytes / SHA-256 | Surface digest | validate / targets / wit / print |
|---:|---|---:|---|---|---|---|
| 1 | `runs/run-20261226-1/target-round-1` | 0 | 4,478 / `403e7422ea48ac58514cb47078aa14897e7e8bfcb1147462dd81c01082653736` | 4,735 / `af3c031d8fb16f3798c44fa8d3a57d0434c10d90131ac988639454cd484c734f` | `b7ef464d…c334` | 0 / 0 / 0 / 0 |
| 2 | `runs/run-20261226-1/target-round-2` | 0 | 4,478 / `403e7422ea48ac58514cb47078aa14897e7e8bfcb1147462dd81c01082653736` | 4,735 / `af3c031d8fb16f3798c44fa8d3a57d0434c10d90131ac988639454cd484c734f` | `b7ef464d…c334` | 0 / 0 / 0 / 0 |

`two_clean_builds.component_sha256_equal = true` and
`artifact_sha256_equal = true`. The `artifact_digest` used by G5 admission is
`af3c031d8fb16f3798c44fa8d3a57d0434c10d90131ac988639454cd484c734f`.
The declaration custom section is appended deterministically after the build;
the raw Cargo component is also byte-identical across the two rounds.

The tested recipe uses `--release` with `opt-level = "s"`, `codegen-units = 1`,
`panic = "abort"`, `strip = "symbols"`, and `lto = false`. The W1 S4 debug
recipe was not used for this lane because the G5 component ceiling is 65,536
bytes and the release build is deterministic across separate target
directories.

---

## 6. Resource limits observed

G5 §1.4 ceilings were not relaxed.

| Limit | G5 ceiling | Observed / evidence | Result |
|---|---:|---|---|
| Component bytes | 65,536 | declared artifact 4,735; raw 4,478 | within limit |
| Guest memory | 16 MiB | declared initial memory 17 pages = 1,114,112 bytes; max public input execution succeeded with the 16 MiB ceiling | within limit; peak not exposed by G5 |
| Table elements | 1,024 | declared table 2 elements | within limit |
| Fuel | 1,000,000,000 | success receipts consumed 321–413; `fuel=1` case trapped `fuel_exhausted`; receipts record `fuel_limit = 1,000,000,000` | within limit |
| Input bytes | 1 MiB | max input that fits the public CBOR envelope is 1,048,309 bytes; `input_bytes = 4` refused `input_too_large` | within limit; envelope cap binds first |
| Output bytes | 1 MiB | max observed public output is 1,048,312 bytes; `output_bytes = 3` denied `output_too_large` | within limit |
| Depth | 1 | depth 1 allowed; depth 2 refused `depth_exceeded` | within limit |

**Envelope interaction:** the public execution envelope is a CBOR map capped at
1 MiB by the G5 host. With this guest the maximum input that fits the envelope
is 1,048,309 bytes and yields a 1,048,312-byte output. The E golden maximum
(input 1,048,573, output 1,048,576) is semantically valid within the 1 MiB
output ceiling but cannot pass through public `execute_step` because the
envelope would be 1,048,840 bytes. This is recorded as a G6 decision, not a
Rust guest failure.

---

## 7. Protected paths

- `git diff --name-only HEAD` was empty at the final run.
- Protected-path diff (`v29/wasm`, `v29/wasm/pgagent_wasm`, `v29/tests`,
  `v29/migrations.py`, `v29/.scratch/g5-spikes`, `v26`, `uv.lock`,
  `docs/designs/v29-g0`, `v29/.scratch/g5-executor-wp6`) was empty.
- Shared prefix `/Users/wxl/Projects/pgembed/src/pgembed/pginstall` contains no
  `pgagent_wasm*` files.
- No commit, push, provider call, network call, or owner/signoff artifact was
  created.
- Writes were limited to `v29/.scratch/g6-preflight/rust/**` and this report.

---

## 8. Remaining blockers / decisions

These do not block the Rust guest preflight exit conditions; they are G6
formal-pipeline decisions or G5 gaps exposed by the backfill:

1. **Build/attestation producer.** G5 has no public build/attestation producer
   API. This lane inserted `artifact_build` / `artifact_build_attestation`
   rows with the same direct SQL harness used by the G5 executor tests. A G6
   formal pipeline needs a real producer contract (or an explicitly accepted
   harness boundary).
2. **Public denial reasons.** G5 public `execute_step` masks trust-chain
   denials to `executor_unwired`. G6 needs a public reason surface or a
   gate-level distinction if callers must observe `input_too_large`,
   `depth_exceeded`, `malformed_envelope`, etc.
3. **1 MiB envelope vs 1 MiB output.** The G5 public CBOR envelope cap blocks
   the E golden max case (input 1,048,573, output 1,048,576). G6 must decide
   the formal envelope framing/limit or provide a direct component harness for
   this boundary.
4. **UTF-16 resolver gap.** The G5 resolver accepts the UTF-16
   string-encoding component with the UTF-8 surface digest. G6 must bind
   canonical string encoding or explicitly gate this case.
5. **Trap reason taxonomy.** G5 `classify_trap` reports `memory_exceeded` for
   the out-of-bounds return-area pointer case where E expects `trap`. G6 must
   settle the reason taxonomy.
6. **Corpus scope.** The E corpus is a preflight corpus, not a G6 formal gate.
   Stable IDs, digests, and runtime-unverified/gap cases should be migrated
   into the formal G6 vector path with live gate evidence.
7. **Production activation.** G5 production activation remains disabled; no
   shared `pgembed` prefix was written.

---

## 9. Recommendation for the G6 formal Rust pipeline

Adopt the following minimal build contract, which was exercised end to end by
this lane:

1. **Toolchain pins:** Rust `1.96.0`, target `wasm32-wasip2`, wit-bindgen
   `=0.64.1` with `default-features = false` and features
   `["macros", "realloc"]`, wasm-tools `1.263.0`, independent
   `Cargo.toml`/`Cargo.lock`/vendor tree. Do not use the machine default
   nightly, `wasm32-unknown-unknown`, or WASI. Do not modify global Cargo
   configuration or the repository-root lockfiles.
2. **Guest shape:** `#![no_std]` + `extern crate alloc` + `core`; per-instance
   bump allocator, canonical `cabi_realloc`, `memcmp`, panic handler reaching
   `wasm32::unreachable()`. No std/WASI runtime. Rust 1.96.0's
   `wasm-component-ld` emits the component directly; `cargo-component` is not
   required and was not used.
3. **Build:** run exactly
   `cargo +1.96.0 build --target wasm32-wasip2 --release --offline --locked`
   from the guest crate with a clean per-round `CARGO_TARGET_DIR`; the tested
   release profile is `opt-level = "s"`, `codegen-units = 1`,
   `panic = "abort"`, `strip = "symbols"`, `lto = false`. Verify two clean
   builds are byte-identical.
4. **Packaging:** append the canonical `pgagent:component` declaration custom
   section deterministically; verify zero top-level imports, one `step` export,
   WASI-off, declaration canonicality, and the resolved surface digest
   `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`.
   Run `wasm-tools validate` and `wasm-tools component targets` with the exact
   expected WIT.
5. **Size and resources:** enforce the G5 §1.4 ceilings without relaxation;
   the tested preflight artifact is 4,735 bytes. Record the 1 MiB CBOR envelope
   interaction and decide whether the formal G6 gate needs envelope framing or
   a direct component harness for the max-output golden.
6. **G5 path:** exercise real admission, approval, build/attestation, CAS,
   public `execute_step`, and receipts. Expected preflight evidence:
   raw component `403e7422…`, declared artifact/`artifact_digest`
   `af3c031d…`, surface `b7ef464d…`, 26 receipts in the final run (including
   E golden), and no `v29_cordis.requests` writes.
7. **Corpus:** run the E golden corpus (16 cases, 20 repeats; 19 through
   public `execute_step`, 1 envelope-blocked with the E-documented
   interaction) and the E ABI-negative corpus (45/45 component
   admission/resolver/SQL-admission matches; 11 runtime cases with 10 exact
   reason matches and the `NEG-RETURN-AREA-POINTER-01` classification note).
8. **Close the G6 gaps before claiming a formal gate:** real build/attestation
   producer, public denial reason surface, envelope/1 MiB decision, UTF-16
   canonical-string binding, trap taxonomy, and live formal-corpus gate.

This lane's verdict is **GO for the Rust guest preflight** with the above
G6 formal-pipeline recommendations. It is not a G6 formal gate GO and does not
authorize G5 production activation.
