# v25 M1 B1 r17g prefix closure-rebind independent static review

**ACCEPTED**

`blocking: []`

Date: 2026-11-17  
Reviewer scope: independent static candidate review from raw bytes and fresh, bounded checks  
Revision: `r17g-prefix-closure-rebind-01`  
Branch: `v25/m1-b1-closeout-2026-11-15`  
HEAD: `324ca7396b7f72ce5de8555766162bed618a630f`  
Pinned check interpreter: `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B`

This decision accepts only the unsigned static r17g candidate. It does not allocate the replacement opportunity, sign a release, authorize or run PREPARE, authorize or perform a launch, or claim B1 completion.

## Inputs reviewed

Worktree root, abbreviated as `ROOT` below:

```text
/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
```

Candidate lane:

```text
ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17g-prefix-closure-rebind-01/lanes/prefix
```

Consumed base lane:

```text
ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/prefix
```

I did not execute `BUILD-R17G.py`, `VERIFY-R17G.py`, `controls/STARTUP-CHECK-R17G.py`, `PREPARE.py`, or `ROOT-OWNED-VALIDATION.py`: the first three have receipt-writing tails, PREPARE is a later gate, and the root validator creates the run scope and spawns the outer. The fresh checks below independently reproduced the read-only validation path without creating a receipt.

## Recomputed pins

Sizes are decimal bytes; hashes are SHA-256 over the raw file bytes. All seven assigned candidate pins matched exactly.

| File, relative to the revision | Size | SHA-256 |
|---|---:|---|
| `lanes/prefix/LITERAL-SPEC.json` | 116307 | `0bfaa802823b0763d64957d6034df7b939fb26dc4eb0af00dc12332517c7cbc9` |
| `lanes/prefix/ROOT-OWNED-VALIDATION.py` | 15848 | `f88a59fd3167587c00ce18b16cd2f8ac7ce0b4b071036a3c6b1ceda31f2d7e9a` |
| `lanes/prefix/ROOT-OWNER-LAUNCH.json` | 1209 | `00cf6998f1fb7478c09cb43343faf5bb685d63ae21a86b2daa532c05a6331236` |
| `lanes/prefix/LANE-RELEASE-FIELD-CONTRACT.json` | 2071 | `4aab224553a3fe7eedb57da77b4b7a0d31a7fda412eaaefcd84b44f800508a36` |
| `lanes/prefix/UPSTREAM-INPUTS.json` | 3609 | `05d317d3b1544cc2e9db2911ff8609f612c67c25c8fd3bcfb02c7f71968f49b8` |
| `VERIFY-R17G-RECEIPT.json` | 2655 | `14ac1f880782ab1da8fcfc160e633fb2e70d62c7f881163b9ef43adb970bdf69` |
| `controls/STARTUP-CHECK.json` | 1671 | `06877158f40244e5ec58f8a2516570e295c103cfef2a742ec7e47d33f64bf004` |

Additional independently recomputed byte identities:

| Object | Size | SHA-256 | Observed meaning |
|---|---:|---|---|
| Consumed `LITERAL-SPEC.json` | 108503 | `a908e2ecef912308bf71e26c872771616179dfd051a0ae773368ad4c99896c19` | Unchanged raw old spec used for the diff |
| `v25/harness/m1_b1_outer.py` payload | 59615 | `743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94` | Declared and actual payload pin agree |
| `PROPOSED-PYTHON-CLOSURE.json` | 25793 | `18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da` | Format `v25-b1-full-python-closure`, `v=1`, 135 rows |
| `PYTHON-CLOSURE-R17.json` | 21916 | `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03` | Same format, `v=2`, 112 rows |
| `EVIDENCE-INDEX.json` | 8826 | `3a8cbc4a56d0da3d18b9badecab71eb5d4aeb043572a836afb94e60279917f17` | Index bytes |
| `FAILED-PREFIX-DISPOSITION.json` | 2911 | `82e5c16875491d3622680774a368f8fc87141814eb7b7c4e64743bccf8f0d61f` | Disposition bytes |
| `history/R17F-PREFIX-ATTEMPT.json` | 3075 | `1055d72df2c26482c02f1b7779f35c5bfaf45584c00bab811c80f5a68c09889c` | History manifest bytes |
| `R17G-DELTA.json` | 2191 | `eeabf5f44dba241ffe0b3e61b2798baaf1a5c2bc29e89bd31c867ac4063fdaba` | Delta metadata bytes |
| Coordination log | 1107 | `87b1c50db1bcaf1747e3b21adfa76ce06e808767957d8462c6d4be477f5333d6` | Matches upstream and evidence-index pins |

The seven reused lane support/authority files were also byte-compared against the consumed base, not merely checked against their new-path pin rows:

| File | Size | SHA-256, identical in base and r17g |
|---|---:|---|
| `PREPARE.py` | 13609 | `50ab405ec06989c1836a2599f440fdc78d36402086f9669df59cf3a3eaf2fce4` |
| `INDEPENDENT-ACCEPTANCE-INPUTS.json` | 23147 | `c67ef16724efd358d67de1466889018dd402141895f159f6a246918bbaa1c42c` |
| `STATIC-READ-PINS.json` | 13676 | `3a5df2dcd7fa49e32e510900a10e9639a214b11961d61d0a3db243e0fe320354` |
| `PACKAGE-MANIFEST.json` | 6794 | `7e0c732aed4f9d4687a29e08983f6db73a346e6e4caf463a25c08bb23bb0fb2e` |
| `PREDECESSOR-ACCEPTANCE.json` | 386 | `875745a0f59b6e51aa4b2109f8b2e0cd6877ba862701243447cb3b94bc37f7d8` |
| `RESERVE-ADMISSION.json` | 2054 | `8b6fd88518fce8d34e510f242760b75f08a560cb2147f1a1c2de889b93fbbbd9` |
| `ROOT-CANDIDATE-RELEASE.json` | 1969 | `fd984f34e1997fbd0d48a2739ee6bdcf4baae9ae4ac858068e8e154d7dfd599b` |

## Findings by required check

### 1. Raw old/new repair derivation — PASS

Both old and new launch argv arrays contain 44 elements. Comparing corresponding raw JSON values produced exactly:

```text
[30, 38, 40, 42]
```

- Index 30 changes only the `--evidence-dir` value from the consumed lane's `run-01/guardian` to the r17g lane's `run-01/guardian`.
- Index 38 changes the worker `--python-closure` path from `PROPOSED-PYTHON-CLOSURE.json` to `PYTHON-CLOSURE-R17.json`.
- Index 40 changes the worker closure size from string `25793` to string `21916`.
- Index 42 changes the worker closure SHA-256 from `18d81bf9…` to `6b6ffa82…`.
- Every other launch argv element is unchanged, including the already-correct outer closure triple at indices 17/19/21.

The before worker triple resolves to raw v1 bytes `25793 / 18d81bf9e61b…`, 135 files. The after worker triple resolves to raw v2 bytes `21916 / 6b6ffa824d29…`, 112 files. The expected-worker triple equals the repaired launch worker triple. The payload remains exactly `59615 / 743be9d2e9ec…` in both declaration and actual file bytes.

### 2. Fresh-process outer and worker argv reconstruction — PASS

A fresh pinned-interpreter process imported the production functions and called:

```python
full_entry_argv(
    Path(spec['payload']['path']),
    spec['argv'][spec['argv'].index('--mode'):],
    layer='outer',
    python_closure=(c['path'], c['size'], c['sha256']))
```

The result was exactly `spec['argv']`: 44 elements, canonical-JSON SHA-256 `cbc9e5974749610fd934cd4b473a4a9fb77116396a2a73be64976bde87d2cd36`.

The same process constructed the external binding with `external_binding_from_cli` and called:

```python
worker_entry_argv(
    'full', Path(spec['prepared_cargo_home']),
    Path(spec['guardian_root']) / 'batch',
    external_binding=binding,
    python_closure=(c['path'], c['size'], c['sha256']),
    diagnostic_stop_after_prior=True)
```

The result was exactly `spec['expected_worker_argv']`: 46 elements, canonical-JSON SHA-256 `cae9be37bbe692ba838268ba24656464b4c4761fbffaaaa7f7e3cd1e4a44a4fa`.

Spawn and socket audit events were denied for this check; none was observed.

### 3. Fresh bounded startup check — PASS

A second fresh pinned-interpreter process performed the read-only portion of the candidate startup check using the actual launch and expected-worker argv:

- Both extracted worker triples equal `spec['python_closure']` after converting only the declared size to argv string form.
- The v2 document has the required format/version and 112 rows.
- `full_python_identity((v2_path, 21916, 6b6ffa82…))` returned a nonempty identity with keys `base_prefix`, `closure_input`, `files`, `flags`, `imports`, `interpreter`, `prefix`, `resolved_interpreter`, and `search_path`.
- The raw v1 document has `v=1` and 135 rows. Passing its actual path/size/hash to the same production `full_python_identity` raised `Unverified` whose string was exactly `b1_full_closure_schema`.
- An audit hook denied subprocess, fork/exec/spawn, and socket events throughout. The observed denied-event list was empty; no process or socket was created.

The checker script's receipt-writing tail was deliberately not run. Its existing receipt was byte-verified, but the decision rests on the independent fresh execution above.

### 4. Validator/launch pins and old-lane references — PASS

- The validator contains exactly one inline pin tuple with the recomputed current spec size/hash, `116307 / 0bfaa802…`.
- `ROOT-OWNER-LAUNCH.json['root_owned_validation']` exactly equals the recomputed new validator path, size, SHA-256, and mode (`0600`).
- There are zero consumed-lane `…/r17-wi3-rss4gib-01/lanes/prefix` strings in the active spec after removing only `original_campaign_history`.
- Seventeen intentional old-lane string occurrences remain under `original_campaign_history`; none escapes that section.
- All 27 pin dictionaries in `original_campaign_history`, including the r17f attempt pins and earlier historical pins, resolve to existing files with matching declared size/hash and declared mode where present.

### 5. Lane/upstream pins and unsigned state — PASS

- Contract pins for `ROOT-CANDIDATE-RELEASE.json`, `RESERVE-ADMISSION.json`, and `PREDECESSOR-ACCEPTANCE.json` resolve to the new-lane copies and match their actual bytes.
- Upstream repeats those same new-lane pins, pins the new `LANE-RELEASE-FIELD-CONTRACT.json`, and matches the new package-manifest hash and coordination-log pin.
- Fourteen nested contract/upstream pin dictionaries were independently byte-verified.
- In the contract, `root_run_release`, `root_final_candidate_release`, `current_controls_independently_accepted`, `R4_named_function_rebind_independently_accepted`, `predecessor_independently_accepted`, `production_authorized`, and `rehearsal_only` are all `false`; `root_runtime_authority_not_issued` is `true`.
- In upstream, the corresponding run/final/current-controls/R4/production/rehearsal flags are all `false`.
- `PENDING` is absent from the active spec and upstream. The copied prefix `PREDECESSOR-ACCEPTANCE.json` still has its intentional `verdict: PENDING`, with predecessor `not_applicable_prefix`; it is not an active spec/upstream release grant.
- New-lane `run-01` and `ROOT-RELEASE.json` are both absent.

### 6. Failed-attempt evidence and disposition — PASS

The preserved raw evidence, rather than the r17g summary alone, establishes:

- `command-result.json`: exit 1, elapsed `0.2194668329993874` seconds, `first_failure=null`, no signals, empty cleanup errors, `group_gone=true`, `group_observation=GONE`, and `leader_reaped=true`.
- `command.stderr`: terminal `v25.harness.common.Unverified: b1_full_closure_schema` from `full_python_identity`/`closure_read`.
- `command-intent.json`, `command-spawn.json`, and `command-result.json` all contain the consumed old spec argv, including the stale v1 worker closure triple.
- `command-intent.json` records `attempt=1` and `retry_forbidden=true`.
- The consumed `run-01` contains only `owner`; `run-01/guardian` does not exist. Thus no guardian/batch command scope was created, consistent with `commands_started=0` and no PG/provider work.
- The disposition and history manifest both record `opportunity_consumed=true` and `retry_forbidden=true`; the disposition also records no PG, provider, carrier, or launchd.
- All eight preserved failed-attempt evidence pins resolve with their exact raw sizes/hashes/modes, and their path set equals `artifacts_preserved`. The consumed spec still matches its old `108503 / a908e2ec…` pin.

The separate owner `launcher-failure.json` is a secondary postflight `FileNotFoundError` while trying to read the absent outer terminal result after this early abort; it does not replace the primary outer error preserved in `command.stderr`.

### 7. Source, qualification, capacity, and R4 reuse — PASS

- The seven support/authority copies listed in the pin table are byte-identical to the consumed base.
- Nested pins in the copied root-candidate release and reserve admission resolve, as do the upstream source/control and R4 receipts and the contract/upstream overlay pins.
- Source identity remains `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`, with 750 source files, consistently across the spec, upstream, root-candidate release, and reserve admission.
- The copied root-candidate release's historical source-finalization/release bits and the reserve's prior independent capacity acceptance remain evidence about those upstream acts, not a new r17g run authorization; the active r17g contract/upstream gates are false.
- The R4 receipt retains `original_check_id=original_prior_A4_exact_function_bytes`, `check_count=1`, exact prior and inverse whole-function checks, and duplicate/normalized rejection, all bound to the same source aggregate.
- A fresh root lane release is still required: lane paths changed and the spec, validator, launch, contract, and upstream bytes differ from the base. Reusing upstream evidence does not bypass that gate.

### 8. Replacement allocation, sign/PREPARE gates, and delta labels — PASS with one non-blocking documentation discrepancy

`C01-PREFIX-R17G-REPLACEMENT-01` is explicitly unallocated in both the spec and disposition. The spec says no root release was issued; the disposition requires root allocation. Delta metadata says no allocation, no PREPARE, and no launch, and all four delta release flags are false. No signature or PREPARE artifact exists in the new lane.

Non-blocking documentation discrepancy in `spec['r17g_rebind']['delta']`:

| Value | Candidate label | Actual location | Correct label |
|---|---|---:|---|
| Worker closure path | `argv[-3]` | index 38; `argv[-3]` is index 41, the string `--python-closure-sha256` | `argv[-6]` |
| Worker closure size | `argv[-5]` | index 40; `argv[-5]` is index 39, the string `--python-closure-size` | `argv[-4]` |
| Worker closure SHA-256 | `argv[-7]` | index 42; `argv[-7]` is index 37, the string `--python-closure` | `argv[-2]` |

This is non-blocking because the labels are descriptive metadata only. The actual argv values, raw positive-index diff, production argv reconstruction, closure identity check, and validator spec pin are all correct. Correcting the labels later would change the pinned spec and therefore require a newly reviewed candidate rather than an unreviewed hot patch.

### 9. Write scope and absence of execution — PASS within the static evidence boundary

- The revision inventory has 22 files, no symlinks, and only the three intended empty `owner-home/{cache,config,data}` directories. New `run-01` and `ROOT-RELEASE.json` are absent.
- AST inspection of the build, verifier, and startup checker found no subprocess, socket, PG-driver, or launchctl imports. Their write call sites are confined to revision/lane files, verification receipts, and `docs/reviews/v25-m1-b1-r17g-coordination-2026-11-17.md`; the builder's unlink/rewrite is confined to the new upstream file during candidate construction.
- No build or checker write target is the consumed live lane. Its raw spec and eight failed-attempt artifacts remain intact.
- This review ran only read-only Python checks. The fresh argv/startup checks denied spawn and socket events and observed none. It did not run PREPARE, sign, apply, launch, start PG/provider/carrier/launchd, or modify a candidate file.
- Before this document, the only candidate-side outputs represented in the revision were the revision/lane files, coordination log, and receipts. This review's sole intentional filesystem write is this review document.

Static files cannot prove a negative about every historical system call outside their recorded evidence, so this finding is deliberately bounded to the raw attempt artifacts, inventoried outputs, code write call sites, and the audited review executions.

## Remaining gates

The following remain unexecuted and are not supplied by this review:

1. Explicit root allocation of `C01-PREFIX-R17G-REPLACEMENT-01`, acknowledging the consumed original r17f opportunity and all prior PREPARE attempts.
2. Root signature flipping the four active release/control flags and issuing one fresh single-PREPARE authorization.
3. New-lane seven-file equality verification, followed by that single PREPARE.
4. Exactly one replacement prefix execution, followed by its own evidence review.

Accordingly, this document is not a B1 closeout or completion claim.

## Exact executed commands and scripts

All shell commands below were run from the worktree root. Python output was JSON or assertions on stdout/stderr; no Python check wrote a file. File contents were additionally inspected with read-only file/search tools, including `BUILD-R17G.py`, `VERIFY-R17G.py`, `controls/STARTUP-CHECK-R17G.py`, the new root validator, the disposition/history/receipts, and the consumed owner evidence.

### A. Repository identity and status

```bash
git branch --show-current && git rev-parse HEAD && git status --short --untracked-files=all
```

Observed branch and HEAD exactly matched the assignment. The worktree already contained extensive unrelated modified/untracked work; no such file was changed by this review.

Scoped pre-write check:

```bash
git status --short --untracked-files=all -- docs/reviews/v25-m1-b1-r17g-prefix-closure-rebind-independent-review-2026-11-17.md docs/reviews/v25-m1-b1-r17g-coordination-2026-11-17.md && git diff -- docs/reviews/v25-m1-b1-r17g-prefix-closure-rebind-independent-review-2026-11-17.md docs/reviews/v25-m1-b1-r17g-coordination-2026-11-17.md
```

This showed only the pre-existing untracked coordination log; the independent review target did not exist.

### B. Raw inventory, pins, argv diff, closure schemas, and delta positions

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B - <<'PY'
import hashlib, json, os, pathlib, stat
ROOT = pathlib.Path('/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d')
REV = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17g-prefix-closure-rebind-01'
LANE = REV / 'lanes/prefix'
OLD = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/prefix'

def pin(p):
    b = p.read_bytes()
    return {'path': str(p), 'size': len(b), 'sha256': hashlib.sha256(b).hexdigest(), 'mode': oct(stat.S_IMODE(p.stat().st_mode))}

print('REVISION_INVENTORY')
files = []
for base, dirs, names in os.walk(REV):
    dirs.sort(); names.sort()
    for name in names:
        p = pathlib.Path(base) / name
        files.append(p)
        print(json.dumps({'relative': str(p.relative_to(REV)), **{k:v for k,v in pin(p).items() if k != 'path'}}, sort_keys=True))
print('file_count', len(files))
print('empty_directories', [str(pathlib.Path(base).relative_to(REV)) for base, dirs, names in os.walk(REV) if not dirs and not names])
print('symlinks', [str(p.relative_to(REV)) for p in files if p.is_symlink()])
print('run_01_exists', (LANE/'run-01').exists(), 'ROOT_RELEASE_exists', (LANE/'ROOT-RELEASE.json').exists())
print('REQUIRED_PINS')
for rel in ['lanes/prefix/LITERAL-SPEC.json','lanes/prefix/ROOT-OWNED-VALIDATION.py','lanes/prefix/ROOT-OWNER-LAUNCH.json','lanes/prefix/LANE-RELEASE-FIELD-CONTRACT.json','lanes/prefix/UPSTREAM-INPUTS.json','VERIFY-R17G-RECEIPT.json','controls/STARTUP-CHECK.json']:
    print(rel, json.dumps(pin(REV/rel), sort_keys=True))
old = json.loads((OLD/'LITERAL-SPEC.json').read_bytes())
new = json.loads((LANE/'LITERAL-SPEC.json').read_bytes())
print('OLD_SPEC_PIN', json.dumps(pin(OLD/'LITERAL-SPEC.json'), sort_keys=True))
print('argv_lengths', len(old['argv']), len(new['argv']), len(new['expected_worker_argv']))
diff = [i for i in range(len(new['argv'])) if old['argv'][i] != new['argv'][i]]
print('argv_diff_indices', diff)
for i in diff:
    print('argv_diff', i, json.dumps({'before': old['argv'][i], 'after': new['argv'][i]}, sort_keys=True))
print('indexed_new_argv')
for i, value in enumerate(new['argv']):
    print(i, repr(value))
def triple(argv):
    cut = argv.index('--')
    j = argv.index('--python-closure', cut + 1)
    assert argv[j+2:j+6:2] == ['--python-closure-size', '--python-closure-sha256']
    return argv[j+1], argv[j+3], argv[j+5]
print('old_launch_triple', json.dumps(triple(old['argv'])))
print('new_launch_triple', json.dumps(triple(new['argv'])))
print('new_expected_worker_triple', json.dumps(triple(new['expected_worker_argv'])))
print('spec_python_closure', json.dumps(new['python_closure'], sort_keys=True))
print('payload_declared', json.dumps(new['payload'], sort_keys=True))
print('payload_actual', json.dumps(pin(pathlib.Path(new['payload']['path'])), sort_keys=True))
for label, argv in [('before', old['argv']), ('after', new['argv'])]:
    c = triple(argv)
    doc = json.loads(pathlib.Path(c[0]).read_bytes())
    print(label+'_closure_actual', json.dumps({'pin': pin(pathlib.Path(c[0])), 'format': doc.get('format'), 'v': doc.get('v'), 'files': len(doc.get('files', []))}, sort_keys=True))
print('r17g_rebind', json.dumps(new['r17g_rebind'], sort_keys=True))
print('negative_index_labels_actual', json.dumps({'path': {'label': 'argv[-3]', 'actual_index': len(new['argv'])-3, 'actual_value': new['argv'][-3], 'correct_negative_index': 38-len(new['argv'])}, 'size': {'label': 'argv[-5]', 'actual_index': len(new['argv'])-5, 'actual_value': new['argv'][-5], 'correct_negative_index': 40-len(new['argv'])}, 'sha256': {'label': 'argv[-7]', 'actual_index': len(new['argv'])-7, 'actual_value': new['argv'][-7], 'correct_negative_index': 42-len(new['argv'])}}, sort_keys=True))
PY
```

### C. Fresh production argv reconstruction

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B - <<'PY'
import hashlib, json, pathlib, sys
ROOT = pathlib.Path('/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d')
SPEC = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17g-prefix-closure-rebind-01/lanes/prefix/LITERAL-SPEC.json'
DENIED = {'subprocess.Popen','os.system','os.fork','os.forkpty','os.posix_spawn','os.exec','pty.spawn'}
def audit(event, args):
    if event in DENIED or event.startswith('socket.'):
        raise RuntimeError('review_denied_io:' + event)
sys.addaudithook(audit)
sys.path.insert(0, str(ROOT))
from v25.harness.m1_b1_identity import external_binding_from_cli
from v25.harness.m1_b1_outer import full_entry_argv, worker_entry_argv
spec = json.loads(SPEC.read_bytes())
c = spec['python_closure']
closure = (c['path'], c['size'], c['sha256'])
outer = full_entry_argv(pathlib.Path(spec['payload']['path']), spec['argv'][spec['argv'].index('--mode'):], layer='outer', python_closure=closure)
ext = spec['external_declaration']
binding = external_binding_from_cli(ext['path'], ext['size'], ext['sha256'])
worker = worker_entry_argv('full', pathlib.Path(spec['prepared_cargo_home']), pathlib.Path(spec['guardian_root']) / 'batch', external_binding=binding, python_closure=closure, diagnostic_stop_after_prior=True)
assert outer == spec['argv'], 'outer_rebuild_mismatch'
assert worker == spec['expected_worker_argv'], 'worker_rebuild_mismatch'
def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
print(json.dumps({'status':'PASS','fresh_process':True,'outer_argv_equal':True,'outer_length':len(outer),'outer_canonical_sha256':digest(outer),'worker_argv_equal':True,'worker_length':len(worker),'worker_canonical_sha256':digest(worker),'guardian_root':spec['guardian_root'],'prepared_cargo_home':spec['prepared_cargo_home'],'external_binding_pin':ext,'spawn_or_socket_events':'denied; none observed'}, sort_keys=True))
PY
```

Observed result: `status=PASS`, both equality flags true, no spawn/socket event.

### D. Fresh bounded startup/negative-control check

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B - <<'PY'
import hashlib, json, pathlib, stat, sys
ROOT = pathlib.Path('/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d')
REV = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17g-prefix-closure-rebind-01'
SPEC = REV / 'lanes/prefix/LITERAL-SPEC.json'
V1 = ROOT / 'prompt-exports/v25-m1-recovery-full-entry-20261112-01/PROPOSED-PYTHON-CLOSURE.json'
DENIED = {'subprocess.Popen','os.system','os.fork','os.forkpty','os.posix_spawn','os.exec','pty.spawn'}
observed = []
def audit(event, args):
    if event in DENIED or event.startswith('socket.'):
        observed.append(event)
        raise RuntimeError('review_denied_io:' + event)
sys.addaudithook(audit)
def pin(path):
    raw = path.read_bytes()
    return len(raw), hashlib.sha256(raw).hexdigest(), stat.S_IMODE(path.stat().st_mode)
def worker_triple(argv):
    cut = argv.index('--')
    j = argv.index('--python-closure', cut + 1)
    assert argv[j+2] == '--python-closure-size'
    assert argv[j+4] == '--python-closure-sha256'
    return argv[j+1], argv[j+3], argv[j+5]
spec = json.loads(SPEC.read_bytes())
c = spec['python_closure']
expected = (c['path'], str(c['size']), c['sha256'])
launch = worker_triple(spec['argv'])
worker = worker_triple(spec['expected_worker_argv'])
assert launch == expected, 'launch_worker_closure_not_spec_closure'
assert worker == expected, 'expected_worker_closure_not_spec_closure'
v2doc = json.loads(pathlib.Path(c['path']).read_bytes())
assert v2doc['format'] == 'v25-b1-full-python-closure'
assert v2doc['v'] == 2 and type(v2doc['v']) is int
assert len(v2doc['files']) == 112
v1doc = json.loads(V1.read_bytes())
assert v1doc['v'] == 1 and len(v1doc['files']) == 135
sys.path.insert(0, str(ROOT))
from v25.harness.common import Unverified
from v25.harness.m1_b1_outer import full_python_identity
identity = full_python_identity((c['path'], c['size'], c['sha256']))
assert identity, 'v2_identity_empty'
negative = None
try:
    size, digest, mode = pin(V1)
    full_python_identity((str(V1), size, digest))
except Unverified as error:
    negative = str(error)
assert negative == 'b1_full_closure_schema', repr(negative)
assert observed == [], observed
print(json.dumps({'status':'PASS','fresh_process':True,'read_only_equivalent_of_startup_check':True,'receipt_writer_executed':False,'launch_triple':launch,'expected_worker_triple':worker,'v2_identity_keys':sorted(identity),'v2_schema':{'format':v2doc['format'],'v':v2doc['v'],'files':len(v2doc['files'])},'v1_negative_control':{'v':v1doc['v'],'files':len(v1doc['files']),'error':negative},'spawn_or_socket_events':observed,'no_launch':True,'no_subprocess':True,'no_pg':True,'no_provider':True,'no_carrier':True,'no_launchd':True}, sort_keys=True))
PY
```

Observed result: `status=PASS`, exact negative error `b1_full_closure_schema`, `spawn_or_socket_events=[]`.

### E. Combined reference, flag, evidence, authority, and gate audit

The following is the corrected aggregation program that produced the `CHECK4` through `CHECK8` and `SUPPLEMENTAL_PIN_SWEEP` PASS outputs reported above.

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B - <<'PY'
import hashlib, json, pathlib, stat
ROOT = pathlib.Path('/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d')
REV = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17g-prefix-closure-rebind-01'
LANE = REV / 'lanes/prefix'
OLD = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/prefix'
LOG = ROOT / 'docs/reviews/v25-m1-b1-r17g-coordination-2026-11-17.md'
load = lambda p: json.loads(p.read_bytes())
spec, oldspec = load(LANE/'LITERAL-SPEC.json'), load(OLD/'LITERAL-SPEC.json')
contract, upstream = load(LANE/'LANE-RELEASE-FIELD-CONTRACT.json'), load(LANE/'UPSTREAM-INPUTS.json')
launch, disposition = load(LANE/'ROOT-OWNER-LAUNCH.json'), load(REV/'FAILED-PREFIX-DISPOSITION.json')
index, history = load(REV/'EVIDENCE-INDEX.json'), load(REV/'history/R17F-PREFIX-ATTEMPT.json')
delta = load(REV/'R17G-DELTA.json')
def pin(path):
    path = pathlib.Path(path)
    raw = path.read_bytes()
    return {'path':str(path),'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'mode':stat.S_IMODE(path.stat().st_mode)}
def check_pin(row):
    actual = pin(row['path'])
    assert pathlib.Path(row['path']).is_absolute() and pathlib.Path(row['path']).is_file(), row['path']
    for key in ('size','sha256','mode'):
        if key in row: assert row[key] == actual[key], (row['path'],key,row[key],actual[key])
    return actual
def walk(value, path='$'):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items(): yield from walk(child, path+'.'+key)
    elif isinstance(value, list):
        for i, child in enumerate(value): yield from walk(child, path+f'[{i}]')
def pin_rows(value):
    return [(path,row) for path,row in walk(value) if isinstance(row,dict) and {'path','size','sha256'} <= set(row)]
# Check 4: inline and launch validator pins, old-lane exclusion, history pins.
spec_raw = (LANE/'LITERAL-SPEC.json').read_bytes()
inline = "'size': " + str(len(spec_raw)) + ", 'sha256': '" + hashlib.sha256(spec_raw).hexdigest() + "'"
valtext = (LANE/'ROOT-OWNED-VALIDATION.py').read_text()
assert valtext.count(inline) == 1
assert launch['root_owned_validation'] == pin(LANE/'ROOT-OWNED-VALIDATION.py')
active = {k:v for k,v in spec.items() if k != 'original_campaign_history'}
assert str(OLD) not in json.dumps(active)
old_refs = [path for path,row in walk(spec) if isinstance(row,str) and str(OLD) in row]
assert old_refs and all(path.startswith('$.original_campaign_history.') for path in old_refs), old_refs
for path,row in pin_rows(spec['original_campaign_history']): check_pin(row)
print('CHECK4', json.dumps({'validator_inline_spec_pin_count':valtext.count(inline),'launch_validator_pin':launch['root_owned_validation'],'active_old_lane_refs':0,'history_old_lane_reference_count':len(old_refs),'history_pin_rows_verified':len(pin_rows(spec['original_campaign_history']))}, sort_keys=True))
# Check 5: new-lane pins, unsigned active authority, no active PENDING, absent execution artifacts.
for key in ('root_run_release','root_final_candidate_release','current_controls_independently_accepted','R4_named_function_rebind_independently_accepted','predecessor_independently_accepted','production_authorized','rehearsal_only'):
    assert contract[key] is False, key
for key in ('root_run_release','root_final_candidate_release','current_controls_independently_accepted','R4_named_function_rebind_independently_accepted','production_authorized','rehearsal_only'):
    assert upstream[key] is False, key
assert contract['root_runtime_authority_not_issued'] is True
assert 'PENDING' not in json.dumps(active) and 'PENDING' not in json.dumps(upstream)
for key,name in [('root_candidate_release','ROOT-CANDIDATE-RELEASE.json'),('reserve_admission','RESERVE-ADMISSION.json'),('predecessor_audit','PREDECESSOR-ACCEPTANCE.json')]:
    assert contract[key] == pin(LANE/name)
    assert upstream[key] == contract[key]
assert upstream['root_prefix_acceptance'] == contract['predecessor_audit']
assert upstream['root_lane_release'] == pin(LANE/'LANE-RELEASE-FIELD-CONTRACT.json')
assert upstream['package_manifest_sha256'] == pin(LANE/'PACKAGE-MANIFEST.json')['sha256']
assert upstream['updated_coordination_log'] == pin(LOG)
for doc in (contract,upstream):
    for path,row in pin_rows(doc): check_pin(row)
assert not (LANE/'run-01').exists() and not (LANE/'ROOT-RELEASE.json').exists()
print('CHECK5', json.dumps({'contract_false_flags':[k for k in ('root_run_release','root_final_candidate_release','current_controls_independently_accepted','R4_named_function_rebind_independently_accepted','predecessor_independently_accepted','production_authorized','rehearsal_only') if contract[k] is False],'upstream_false_flags':[k for k in ('root_run_release','root_final_candidate_release','current_controls_independently_accepted','R4_named_function_rebind_independently_accepted','production_authorized','rehearsal_only') if upstream[k] is False],'root_runtime_authority_not_issued':True,'active_PENDING':False,'new_lane_pins_resolved':True,'contract_and_upstream_nested_pins_verified':len(pin_rows(contract))+len(pin_rows(upstream)),'run_01_absent':True,'ROOT_RELEASE_absent':True}, sort_keys=True))
# Check 6: raw failed-attempt evidence and preserved pins.
result = load(OLD/'run-01/owner/command-result.json')
intent = load(OLD/'run-01/owner/command-intent.json')
spawn = load(OLD/'run-01/owner/command-spawn.json')
attempt = disposition['attempt']
assert attempt['exit'] == result['exit'] == 1
assert attempt['elapsed_seconds'] == result['elapsed_seconds']
assert attempt['commands_started'] == 0 and attempt['first_failure'] == result['first_failure'] is None
assert attempt['cleanup'] == result['cleanup']
assert result['cleanup']['group_gone'] is True and result['cleanup']['leader_reaped'] is True
assert result['cleanup']['cleanup_errors'] == [] and result['signals'] == []
assert not (OLD/'run-01/guardian').exists() and sorted(p.name for p in (OLD/'run-01').iterdir()) == ['owner']
assert intent['attempt'] == 1 and intent['retry_forbidden'] is True
assert intent['argv'] == result['argv'] == spawn['argv'] == oldspec['argv']
stderr = (OLD/'run-01/owner/command.stderr').read_text()
assert 'v25.harness.common.Unverified: b1_full_closure_schema' in stderr
assert disposition['opportunity_consumed'] is True and disposition['retry_forbidden'] is True
assert disposition['no_pg_started'] is True and disposition['no_provider_called'] is True
assert disposition['no_carrier'] is True and disposition['no_launchd'] is True
assert history['opportunity_consumed'] is True and history['retry_forbidden'] is True
assert history['run_01_guardian_exists'] is False
for row in index['failed_attempt'] + history['run_01_owner_files']: check_pin(row)
assert {r['path'] for r in index['failed_attempt']} == set(disposition['artifacts_preserved'])
print('CHECK6', json.dumps({'exit':result['exit'],'elapsed_seconds':result['elapsed_seconds'],'commands_started':attempt['commands_started'],'guardian_created':False,'run01_entries':['owner'],'group_gone':result['cleanup']['group_gone'],'leader_reaped':result['cleanup']['leader_reaped'],'cleanup_errors':result['cleanup']['cleanup_errors'],'stderr_terminal':'Unverified: b1_full_closure_schema','attempted_once':intent['attempt'],'retry_forbidden':True,'opportunity_consumed':True,'preserved_evidence_pins_verified':len(index['failed_attempt']),'no_pg_or_provider_or_carrier_or_launchd':True}, sort_keys=True))
# Check 7: copied authority/support and their referenced source/qualification/capacity/R4 bytes.
copies = ['PREPARE.py','INDEPENDENT-ACCEPTANCE-INPUTS.json','STATIC-READ-PINS.json','PACKAGE-MANIFEST.json','PREDECESSOR-ACCEPTANCE.json','RESERVE-ADMISSION.json','ROOT-CANDIDATE-RELEASE.json']
copy_rows = []
for name in copies:
    assert (LANE/name).read_bytes() == (OLD/name).read_bytes(), name
    copy_rows.append({'name':name,**{k:v for k,v in pin(LANE/name).items() if k != 'path'}})
for name in ('ROOT-CANDIDATE-RELEASE.json','RESERVE-ADMISSION.json'):
    for path,row in pin_rows(load(LANE/name)): check_pin(row)
for key,row in upstream['receipts'].items(): check_pin(row)
check_pin(upstream['i12_overlay']); check_pin(contract['i12_overlay']); check_pin(contract['R4_rebind'])
root_candidate = load(LANE/'ROOT-CANDIDATE-RELEASE.json')
reserve = load(LANE/'RESERVE-ADMISSION.json')
r4 = load(pathlib.Path(contract['R4_rebind']['path']))
assert root_candidate['source_aggregate'] == reserve['source_aggregate'] == spec['source_aggregate'] == upstream['source_aggregate']
assert root_candidate['source_count'] == spec['source_count'] == upstream['source_count'] == 750
assert root_candidate['root_final_candidate_release'] is True and root_candidate['source_finalization_authorized'] is True
assert reserve['independently_accepted'] is True and reserve['method_adopted_by_root'] is True
assert r4['source_aggregate'] == spec['source_aggregate'] and r4['original_check_id'] == 'original_prior_A4_exact_function_bytes'
assert r4['check_count'] == 1 and r4['run_prior_exact'] is True and r4['inverse_whole_function_exact'] is True and r4['duplicate_and_normalized_rejected'] is True
assert (LANE/'LANE-RELEASE-FIELD-CONTRACT.json').read_bytes() != (OLD/'LANE-RELEASE-FIELD-CONTRACT.json').read_bytes()
assert (LANE/'UPSTREAM-INPUTS.json').read_bytes() != (OLD/'UPSTREAM-INPUTS.json').read_bytes()
print('CHECK7', json.dumps({'byte_identical_copies':copy_rows,'source_aggregate':spec['source_aggregate'],'source_count':spec['source_count'],'historical_source_release_reused':True,'capacity_admission_reused':True,'R4_exact_function_rebind_reused':True,'referenced_authority_pins_resolve':True,'fresh_root_lane_release_still_required':True,'reason':'new lane paths and changed contract/upstream/spec/validator/launch bytes'}, sort_keys=True))
# Check 8: unallocated replacement, no sign/PREPARE/launch, and actual delta-label positions.
assert spec['r17g_rebind']['opportunity'] == disposition['replacement_opportunity'] == 'C01-PREFIX-R17G-REPLACEMENT-01'
assert spec['r17g_rebind']['opportunity_allocated'] is False and spec['r17g_rebind']['root_release_issued'] is False
assert disposition['replacement_allocated'] is False and disposition['root_allocation_required'] is True
assert delta['opportunity_allocated'] is False and delta['prepare_executed'] is False and delta['launch'] is False
assert all(v is False for v in delta['root_release_flags'].values())
labels = spec['r17g_rebind']['delta']
expected_correct = ['argv[-6] worker closure path','argv[-4] worker closure size','argv[-2] worker closure sha256','lane path relocation']
print('CHECK8', json.dumps({'replacement_opportunity':disposition['replacement_opportunity'],'opportunity_allocated':False,'root_release_issued':False,'prepare_executed':False,'launch':False,'sign_gate_executed':False,'metadata_labels_actual':labels,'metadata_labels_corrected':expected_correct,'documentation_discrepancy':labels != expected_correct,'actual_changed_value_indices':{'path':38,'size':40,'sha256':42},'classification':'non-blocking: labels only; argv bytes and positive-index diff are correct'}, sort_keys=True))
# Verify every pin in the active spec and evidence index as an additional consistency sweep.
for path,row in pin_rows(active): check_pin(row)
for path,row in pin_rows(index): check_pin(row)
print('SUPPLEMENTAL_PIN_SWEEP', json.dumps({'active_spec_pins_verified':len(pin_rows(active)),'evidence_index_pins_verified':len(pin_rows(index)),'failures':[]}, sort_keys=True))
PY
```

This is the exact corrected aggregation program; its outputs were:

```text
CHECK4: active_old_lane_refs=0; history_old_lane_reference_count=17; history_pin_rows_verified=27
CHECK5: active_PENDING=false; nested pins verified=14; new run/release absent
CHECK6: exit=1; commands_started=0; group_gone=true; leader_reaped=true; preserved pins=8
CHECK7: seven byte-identical copies; source_count=750; referenced authority pins resolve
CHECK8: replacement unallocated; no sign/PREPARE/launch; metadata discrepancy identified
SUPPLEMENTAL_PIN_SWEEP: active_spec_pins_verified=7; evidence_index_pins_verified=26; failures=[]
```

Reviewer harness note: the first invocation of this aggregation program used a traversal that yielded only dictionaries/lists and then incorrectly tried to filter that traversal for strings. It stopped at `AssertionError: []` while collecting old-lane string paths. I corrected only the traversal to `yield path, value` for every node and reran the complete program above. This was a reviewer-script defect, not a candidate assertion failure; no candidate byte was changed.

### F. Raw attempt/spec field inspection

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B - <<'PY'
import json, pathlib
ROOT = pathlib.Path('/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d')
REV = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17g-prefix-closure-rebind-01'
OLD = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/prefix'
spec = json.loads((REV/'lanes/prefix/LITERAL-SPEC.json').read_bytes())
print('spec_keys', sorted(spec))
print('original_campaign_history_keys', sorted(spec['original_campaign_history']))
print('original_campaign_history_nonpins', json.dumps({k:v for k,v in spec['original_campaign_history'].items() if k not in ('pins','r17f_prefix_attempt')}, sort_keys=True))
print('history_pin_count', len(spec['original_campaign_history']['pins']))
print('attempt_without_pins', json.dumps({k:v for k,v in spec['original_campaign_history']['r17f_prefix_attempt'].items() if k != 'pins'}, sort_keys=True))
print('attempt_pin_count', len(spec['original_campaign_history']['r17f_prefix_attempt']['pins']))
for key in ('status','execution_state','rehearsal_only','production_authorized','source_aggregate','source_count','guardian_root','prepared_cargo_home','worker_payload','external_declaration'):
    print('spec_field', key, json.dumps(spec.get(key,'<absent>'), sort_keys=True))
result = json.loads((OLD/'run-01/owner/command-result.json').read_bytes())
print('command_result_summary', json.dumps({k:v for k,v in result.items() if k not in ('argv','guardian_source','inner_source')}, sort_keys=True))
print('command_result_argv_length', len(result['argv']))
intent = json.loads((OLD/'run-01/owner/command-intent.json').read_bytes())
print('command_intent_summary', json.dumps({k:v for k,v in intent.items() if k not in ('argv','environment','owner_identity')}, sort_keys=True))
print('command_intent_environment_keys', sorted(intent['environment']))
spawn = json.loads((OLD/'run-01/owner/command-spawn.json').read_bytes())
print('command_spawn_summary', json.dumps({k:v for k,v in spawn.items() if k != 'argv'}, sort_keys=True))
print('run01_entries', sorted(p.name for p in (OLD/'run-01').iterdir()))
print('owner_entries', sorted(p.name for p in (OLD/'run-01/owner').iterdir()))
print('guardian_exists', (OLD/'run-01/guardian').exists())
print('old_ROOT_RELEASE_exists', (OLD/'ROOT-RELEASE.json').exists())
PY
```

### G. Static write-scope and post-check pin audit

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B - <<'PY'
import ast, hashlib, json, pathlib, stat
ROOT = pathlib.Path('/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d')
REV = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17g-prefix-closure-rebind-01'
LANE = REV / 'lanes/prefix'
OLD = ROOT / 'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/prefix'
for relative in ('BUILD-R17G.py','VERIFY-R17G.py','controls/STARTUP-CHECK-R17G.py'):
    path = REV / relative
    tree = ast.parse(path.read_bytes(), filename=str(path))
    imported = set()
    calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import): imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom): imported.add(node.module)
        elif isinstance(node, ast.Call):
            try: name = ast.unparse(node.func)
            except Exception: name = '<dynamic>'
            if name in {'write','os.open','os.unlink','os.chmod','pathlib.Path.mkdir','REV_G.mkdir','LOG.parent.mkdir','CTL.mkdir'} or name.endswith('.mkdir'):
                calls.append({'line':node.lineno,'call':name})
    forbidden = sorted(imported & {'subprocess','socket','psycopg','psycopg2','launchctl'})
    assert not forbidden, (relative,forbidden)
    print('STATIC_WRITE_AUDIT', json.dumps({'file':relative,'imports':sorted(imported),'forbidden_process_network_imports':forbidden,'write_and_directory_call_sites':calls}, sort_keys=True))
expected = {
'lanes/prefix/LITERAL-SPEC.json':(116307,'0bfaa802823b0763d64957d6034df7b939fb26dc4eb0af00dc12332517c7cbc9'),
'lanes/prefix/ROOT-OWNED-VALIDATION.py':(15848,'f88a59fd3167587c00ce18b16cd2f8ac7ce0b4b071036a3c6b1ceda31f2d7e9a'),
'lanes/prefix/ROOT-OWNER-LAUNCH.json':(1209,'00cf6998f1fb7478c09cb43343faf5bb685d63ae21a86b2daa532c05a6331236'),
'lanes/prefix/LANE-RELEASE-FIELD-CONTRACT.json':(2071,'4aab224553a3fe7eedb57da77b4b7a0d31a7fda412eaaefcd84b44f800508a36'),
'lanes/prefix/UPSTREAM-INPUTS.json':(3609,'05d317d3b1544cc2e9db2911ff8609f612c67c25c8fd3bcfb02c7f71968f49b8'),
'VERIFY-R17G-RECEIPT.json':(2655,'14ac1f880782ab1da8fcfc160e633fb2e70d62c7f881163b9ef43adb970bdf69'),
'controls/STARTUP-CHECK.json':(1671,'06877158f40244e5ec58f8a2516570e295c103cfef2a742ec7e47d33f64bf004')}
for rel,(size,digest) in expected.items():
    raw = (REV/rel).read_bytes()
    assert (len(raw),hashlib.sha256(raw).hexdigest()) == (size,digest), rel
oldspec = (OLD/'LITERAL-SPEC.json').read_bytes()
assert (len(oldspec),hashlib.sha256(oldspec).hexdigest()) == (108503,'a908e2ecef912308bf71e26c872771616179dfd051a0ae773368ad4c99896c19')
assert not (LANE/'run-01').exists() and not (LANE/'ROOT-RELEASE.json').exists()
assert not (REV/'ROOT-RELEASE.json').exists()
review = ROOT / 'docs/reviews/v25-m1-b1-r17g-prefix-closure-rebind-independent-review-2026-11-17.md'
print('WRITE_SCOPE_RESULT', json.dumps({'candidate_required_pins_unchanged':True,'consumed_lane_spec_unchanged':True,'new_run_01_absent':True,'new_ROOT_RELEASE_absent':True,'review_document_preexisting':review.exists(),'candidate_file_count':sum(len(names) for _,_,names in __import__('os').walk(REV)),'builder_write_scope':['revision files','docs/reviews/v25-m1-b1-r17g-coordination-2026-11-17.md','verification receipts'],'live_lane_writes_by_review':False,'prepare_sign_apply_launch_by_review':False,'pg_provider_carrier_launchd_by_review':False}, sort_keys=True))
PY
```

This found no forbidden process/network imports, 22 candidate files, unchanged required pins and consumed-spec pin, and no new run/release. The review target was absent before writing.

## Final review-boundary statement

The material checks pass from raw bytes and independent fresh execution. The sole discrepancy found is the non-executable negative-index documentation error described in check 8. Root allocation, signature, PREPARE, and the replacement execution remain future gates and were not performed.
