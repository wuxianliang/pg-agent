# r17j full1 lane rebind — independent review

- Date: 2026-11-17 (CST)
- Reviewer: independent reviewer session
- Scope: **r17j lane rebind only; not production, not B1, not M1**
- Verdict: **PASS — no blocking issue; r17j is launchable as-is on the sealed r17i closure with no further package mutation**
- Method: read-only byte/hash/mode recomputation and static replay. `PREPARE.py` and `ROOT-OWNED-VALIDATION.py` were **not** executed. No package byte, Git index, or launch state was changed.

## 1. Blocker disposition

The r17i blocker was that its sealed validator still carried the r17d closure literals. r17j corrects exactly those literals and the spec pin:

| validator literal | r17j value | matches |
|---|---|---|
| `_production` | `r17i-full1-release-01/PRODUCTION-CONSUMER.py`, 11,884 B, `d529e055709edbc21e911fc9b57d55bd73b85ea75089cea173502ac2f388b177` | r17i closure |
| `_acceptance` | `r17i-full1-release-01/FORWARD-CAPACITY-ACCEPTANCE-R17I.json`, 7,145 B, `4141a5ba68a2c4852d282eeeceb561b465f716b883f2d396b13ab719a20d6269` (includes acceptance `markdown` and `forward_module` pins) | r17i closure |
| `_forward_module` | `r17i-full1-release-01/FORWARD-CAPACITY.py`, 6,565 B, `5fe6d8c0049588b88f2072bfc1b5a1415372d63a52c7b402d98ed65a9ab6768c` | r17i closure |
| `static_recipe` | `r17i-full1-release-01/rendered/full1-RESERVE-RECIPE-R17I.json`, 4,545 B, `d6b3773769150fcc2b1a28a152ec3f40a4137feaaca9a1248c95e7b8ad488d22` | r17i closure |
| LITERAL-SPEC pin | `r17j-full1-release-01/lanes/full1/LITERAL-SPEC.json`, 125,393 B, `c83282076bddd177a24ac2ecc61c5967a3797ad0b82afb7d84eba2bb548f31ec` | r17j spec |

`diff` of the r17i and r17j validators shows **only five changed lines** (52, 73, 74, 76, 95). The r17j validator contains no `r17d-release-01`, no old spec `ef6d2448…`, and no old validator `f64d8ea2…`.

`assert_production_reserve` was independently called with the r17i `PRODUCTION-CONSUMER.py`, the r17j `RESERVE-ADMISSION.json`, and the r17i acceptance pin. It returned:

```json
{"A_fwd":2307661824,"B_fwd":2300724597,"C_fwd":2309402624,"D_fwd":2309402624,"R_candidate":2478190592}
```

`R_candidate == reserve["R_unmaterialized"]`. The r17i blocker is closed.

## 2. Package and seal facts

- r17i seal: 25 members, 25/25 size/mode/SHA match. 40 files total = 25 seal members + `SEAL-R17I.json` + 13 `preflight-01/*` + `ROOT-RELEASE.json`; those 14 are the expected runtime extras, no others.
- r17j seal: 16 members, 16/16 match. 17 files total = 16 members + `SEAL-R17J.json`; **no unsealed package file**.
- `owner-home/{cache,config,data}` are empty 0700 directories; `run-01`, `carrier-01`, `I12-CALLER.lock` are absent.
- r17i closure: all six `closure_reused` rows match the sealed r17i bytes; r17j has no closure copies and no closure byte was rewritten.
- `R17J-DELTA.json`: 9 changed rows and 5 inherited rows all match actual r17i/r17j bytes; `no_closure_byte_changed=true`, `no_source_change=true`; all package flags false.
- `ROOT-ADOPTION-R17J.json`: adopts the r17i reserve/closure, all package flags false, `production_authorized=false`.

## 3. Final pins

| artifact | size | SHA-256 |
|---|---:|---|
| r17j `SEAL-R17J.json` | 5,584 | `a104eb17f997539f4cab2aff19a002587f6d4fea8f2da7175a3ba363d004b835` |
| r17j `ROOT-OWNED-VALIDATION.py` | 21,653 | `c512e8587123377914e77866e735ee6e2cf1d989150abb9a0545c6d996ebfac7` |
| r17j `LITERAL-SPEC.json` | 125,393 | `c83282076bddd177a24ac2ecc61c5967a3797ad0b82afb7d84eba2bb548f31ec` |
| r17j `PACKAGE-MANIFEST.json` | 8,747 | `33f63d5390b364f58e0c66f8a50d705c88b71644fb34ef5f273e4c20f98964c0` |
| r17j `UPSTREAM-INPUTS.json` | 3,509 | `a644fd071069358ed4a037a6b73f543dbc06353516d9fe97eb5450229b6ec4d8` |
| r17j `LANE-RELEASE-FIELD-CONTRACT.json` | 4,033 | `1a932eb54d75cc0f9d6e9610c2714ac3b24c5b5ba9e5663f87d41aaba0f47cad` |
| r17j `CARRIER-TEMPLATE.json` | 8,127 | `7227fef99044dc70a31c0b7bf2759e778640e05b73d2079a989404b7a907bc34` |
| r17j `INSTANTIATE-CARRIER-COMMAND.json` | 41,254 | `8ce0c2b478c330b2ea34b36bf91997cbd0c174ef5ac10589d84a8ae2b83f6248` |
| r17j `ROOT-OWNER-LAUNCH.json` | 1,199 | `1aa1c6a6471553f41feaa3948b444bb712761e230f1987966a3ba388bc3f0393` |
| r17i `SEAL-R17I.json` | 8,275 | `b80cec18e164c8c0907120c927211928e29856553b212376237912529f96e03d` |

The validator's final `c512e858…` pin is **identical** in the seal, manifest, owner launch, adoption and delta r17j row. Spec `c8328207…`, template `7227fef9…`, manifest `33f63d53…`, upstream `a644fd07…`, lane release `1a932eb5…`, instantiate `8ce0c2b4…` and owner launch `1aa1c6a6…` agree across every file that references them. No stale pre-write pin remains.

## 4. Required checks

| check | result |
|---|---|
| r17i seal intact (25/25) | **PASS** |
| r17j seal complete (16/16, no unsealed) | **PASS** |
| Six r17i closure files unchanged | **PASS** |
| Validator differs only in the 4 literals + spec pin | **PASS** |
| Four literals equal r17i closure pins | **PASS** |
| No `r17d-release-01` in validator | **PASS** |
| Manifest 26 rows = 14 r5 + 6 r17j + 6 r17i; all live pins match | **PASS** |
| Lane release pins template/reserve/candidate/predecessor + flags | **PASS** |
| Upstream pins manifest/lane/reserve/candidate/predecessor + flags | **PASS** |
| Instantiate template pin, argv tail, `actual_argv == argv` | **PASS** |
| Carrier template lane/label/env r17j | **PASS** (r11 caller latent only) |
| Owner launch validator pin, 4 GiB limits, r17-wi3 profile | **PASS** |
| LITERAL-SPEC lane paths, status/state, HEAD/branch, pins, no run-01 | **PASS** |
| PREPARE byte-identical to r17i; dynamic `BASE`; r17i closure literals | **PASS** |
| r17j reserve pins r17i recipe/forward/acceptance | **PASS** |
| `assert_production_reserve` (read-only call) | **PASS** (R=2,478,190,592) |
| PREPARE static checks (argv, cache, tools, joins) | **PASS** (runtime-only items noted below) |
| Free gate | **PASS** |
| No PG/build processes | **PASS** (0) |
| Lane clean / owner-home empty | **PASS** |
| Package flags all false; no package-level authority claimed | **PASS** |
| Circularity / final-pin agreement | **PASS** |

Additional concrete numbers:

- `argv` recomputed exactly: 43/43 entries; `expected_worker_argv` 45/45 entries.
- `argv[30]` and `expected_worker_argv[32]` are the r17j `run-01/guardian` and `run-01/guardian/batch` paths.
- `b1_source_identity()` = `1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9`, 750 files.
- Manifest: 26/26 rows match path/size/mode/SHA; 14 r5, 6 r17j lane, 6 r17i closure; zero r17j closure, zero r17i lane.
- Cache: 125 approved packages, 125/125 present, 0 missing; dependency manifests 7,997 files.
- `RESERVE-ADMISSION`: `accepted=true`, `independently_accepted=true`, `method_adopted_by_root=true`, `root_package_acceptance=true`, `stage=prelaunch`, `baseline6GiB_excluded=true`; `168,787,968 + 2,309,402,624 = 2,478,190,592`.

## 5. Free gate

`f_bavail = 5,703,962`; `f_frsize = 4,096`; `free = 23,363,428,352`.

`free - R = 23,363,428,352 - 2,478,190,592 = 20,885,237,760 >= 13,958,643,712` → margin **6,926,594,048 bytes**.

Start-free margin: 9,404,784,640 bytes. `free >= run_free 8,589,934,592` → margin 14,773,493,760 bytes.

No `postgres`, `postmaster`, `pg_ctl`, `psql`, `initdb`, `pg_isready`, `createdb`, `dropdb`, `pg_dump`, `cargo`, `rustc`, `clippy-driver` or `rustfmt` process was running.

## 6. Warnings (non-blocking)

1. **Lane-contract receipt coverage.** `LANE-RELEASE-FIELD-CONTRACT.json` directly pins r14/r17h (plus r11/r9) receipts, but has no r17d or r17-wi3 field. The r17d control receipt is pinned in `UPSTREAM-INPUTS.json` (`73391da8…`, 7,181 B); the r17-wi3 resource profile and external declaration are pinned in `ROOT-OWNER-LAUNCH.json` (`b5057a5b…`, 930 B) and `LITERAL-SPEC.json` (`19098b9b…`, 4,670,303 B). The package graph covers all four; the lane contract alone does not. This matches the accepted r17i shape and does not block the validator.
2. **Latent carrier-mode rebinding.** `CARRIER-TEMPLATE.json` still pins the r11 `caller`/`caller_argv_template` and r11 adapter/capacity files; `INSTANTIATE-CARRIER-COMMAND.json` still points its `python_closure` at the r17d closure path (same 6b6ffa82…/21,916 B bytes as the r17h closure). The production validator path runs `LITERAL-SPEC.argv` (the v25 outer harness), **not** the carrier template, so this does not block this launch. A carrier-mode use must rebind these separately.
3. **Exact launch environment.** Validator line 56 requires `dict(os.environ) == LITERAL-SPEC.environment` exactly (14 keys). Root must launch from `cwd=ROOT` with the repo venv Python and a clean environment (e.g. `env -i` with the 14 spec keys), otherwise the validator stops before `run-01` is created. This is an invocation precondition, not a package mutation.
4. **Runtime-only PREPARE inputs.** `PREPARE` was not run. Its git porcelain capture, process snapshot, fresh `B1Inputs` capture, `sandbox-exec` probe and cache/tool capture are expected fresh-runtime inputs. Current read-only equivalents pass: HEAD `324ca739…`, branch `v25/m1-b1-closeout-2026-11-15`, zero blocked processes, source 750/`1a68e6a0…`, cache 125/125, 7,997 dependency files. No blocking unknown was identified.
5. **Mode hygiene.** The r17j `lanes/` directory is 0755 while the package root is 0700; the r17i `lanes/` is 0700. No traversal exposure through the 0700 package root, and no validator/PREPARE check reads this mode. Non-blocking.
6. **Authority wording.** `ROOT-ADOPTION-R17J.json` and `R17J-DELTA.json` carry all-false package flags and claim no package-level launch authority; neither contains a literal “root dispatch authorizes launch” sentence. The new root dispatch remains the sole launch authority. Non-blocking because no package authorization is asserted.
7. **Closure dependency.** The six reused closure files stay in the sealed r17i tree and are referenced by absolute path from r17j. Moving/rewriting r17i would break r17j. r17i is sealed and intact at review time.

## 7. Recommendation

**PASS — recommend root acceptance of r17j, exactly one new dispatch order, exactly one PREPARE, and exactly one full1 launch, with no package mutation.**

Required launch shape:

```text
cwd  = /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
env  = exactly the 14 keys in r17j LITERAL-SPEC.environment
argv = <repo-venv-python> .../r17j-full1-release-01/lanes/full1/ROOT-OWNED-VALIDATION.py \
       --root-release-sha256 <ROOT-RELEASE.json sha256> FULL1_ONLY
```

`PREPARE` must be invoked once with the r17j `UPSTREAM-INPUTS.json` sha `a644fd071069358ed4a037a6b73f543dbc06353516d9fe97eb5450229b6ec4d8` after the new root dispatch is issued. This review does not authorize production, B1 or M1.
