# v25 M1 recovery R1 — evidence-owner correction result (entry04)

Status: **FAIL_STOPPED_NO_RETRY**. Exactly one entry04 batch was attempted; it
stopped on its first unexpected runtime failure. No source fix and no retry were
performed. R1 entry controls did not complete, and B1/M1 are not accepted.
Agent audit v1/v2 are self-checks only; the coordinator independent audit is
still pending via the unrun v3 handoff wrapper/manifest.

## Frozen inputs

- Recovery plan: `docs/plans/v25-m1-completion-recovery-2026-11-12.md`
  SHA-256 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6`.
- R0 result: `docs/reviews/v25-m1-recovery-r0-result-2026-11-12.md`
  SHA-256 `1dcad1e48ad8cec5429309d0d82bcba0a88a1d9d5c90e5bb67189a041f16ec94`.
- Sealed entry03 report:
  `docs/reviews/v25-m1-recovery-r1-repair-result-2026-11-12.md`
  SHA-256 `9e0e5b0590dac2e6903965b0d53a5a5d963e44bae67582bb3e8e93994bd7eec8`.
- Entry03 delivery manifest:
  SHA-256 `75967be51e6f679511c4f6682c4f66788966ce4a2d547c6ac7451c9489e2689f`.
- Entry03 coordinator audit evidence was independently rechecked: child
  `passed=true`, `actual_exit=0`, `stderr_size=0`; entry03 tree and the older
  inputs are unchanged.

## Named defect and exact correction

The named integration defect was real: `run()` created the `run-01` store, then
called `denial_controls(..., evidence, evidence)`; `denial_controls` created a
second `EvidenceStore` over the already-created directory. `layer_main` had the
same seam. The correction is limited to the two authorized source paths:

- `v25/tests/test_b1_recovery_controls.py`
  SHA-256 `20093f183c1dadcbde24f1221ea7983e1fe3947c6fa44cb08906845ff3a262fe`.
- `v25/harness/m1_b1_outer.py`
  SHA-256 `7e8184bc634bb0a36b2dee92df053c9d7eb2cc95e1dc40dafacb0f77df388cf3`.

The test-file delta is the ownership fix only: `denial_controls` now receives
the caller's existing `owner_store` and writes `F1-DENIALS.json` through it;
`assess_shared_worker` no longer constructs stores over child-owned payload or
worker-command directories; host worker stdout/stderr and
`WORKER-ASSESSMENT.json` are written through `execute`'s existing command store;
the nested assessment read now points at `<label>-command`. The outer harness
delta is exactly the private-root rebase from entry03 to entry04. `common.py`,
`private_dir`, `private_file_excl`, `O_EXCL`, and all guard/owner/cleanup
semantics are unchanged.

Static ownership inventory:

- exactly four `store()` constructions, each the sole construction for a fresh
  directory: `run:evidence`, `execute:command`, `layer_main:payload`,
  `shared_worker:worker-command`;
- no `store()` in `denial_controls` or `assess_shared_worker`;
- both denial calls and the host assessment call pass the owning store `s`;
- `main()` still requires a fresh `run-*` path.

The original nine variants, eighteen cases, reasons, preserved bodies, F1 exact
complete-executable/argv/cwd hook, five prespawn denial vectors, independent
barrier, original `/bin/false` denial, inherited controller guard/PGID, host
pipes, 15 s/240 s/1800 s/128 MiB/32 MiB/2 GiB limits, and PG owner `NONE` are
preserved.

## Static freeze (before the one batch)

- Source: 740 files, aggregate
  `72838f344499a3f9ed0b70433043d85f9c3698acdbee2e7c93b7c2302f87079f`.
- `SOURCE-CANDIDATE.json` SHA-256
  `a229979e4d5ed8b195197214ced03d691d03cb9b713cb55291eca51e71427561`.
- `FROZEN-CANDIDATE.json` SHA-256
  `705b99cf0ff3346f119534fc10e768391ab9028862112158bbd58acb5241f1e9`,
  377833 bytes, 773 readset rows.
- `FUTURE-CONTROL-CONTRACT.json` SHA-256
  `8e853a932238699249940df79c75e74f53c723490cc2294711f8690022a71366`.
- `IMMUTABLE-BEFORE.json` SHA-256
  `31f97039a3b6871635d1bfc7d1d35f8bf87570b6a3909893fe48fe6b082e3bb5`,
  203 type-dispatched directory/file rows; `IMMUTABLE-AFTER.json` is byte
  identical, so entry03 and all older inputs did not drift.
- Bootstrap: 9024 bytes,
  `498bbc2fb39b457aad61a7b4a67aabb9b634f119d75b80c5d14adcfffaa10f8c`.
- `RUN.py`: 5575 bytes,
  `f338cb90bbdf48e0fd1db71a32e8dcd5f22c1cbd54fdd6881c614b518506e240`.
- The read-only static pre-batch audit passed with the same source, readset,
  ownership, immutable and vector checks; free space was 13.49 GB.

The two-path source delta and private-root-only outer rebase were statically
proved. The ownership fix is therefore statically closed. The batch did not
reach a full 18-row completion, so this is not a dynamic completion claim.

## The one batch: actual result

Command (from the worktree root):

```text
/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12 \
  -I -S -B prompt-exports/v25-m1-recovery-r1-entry-20261112-04/LAUNCH-ONCE.py \
  1d3e95ab49800a7d363db5312b533a1ac00c1ff0c689377ccaa6d8a1879c6bc8
```

Launcher `LAUNCH-ONCE.py` SHA-256
`1d3e95ab49800a7d363db5312b533a1ac00c1ff0c689377ccaa6d8a1879c6bc8`.

Actual exits:

- launcher `launcher-01`: exit **1**; PID 62150, PGID 62150; cleanup
  `leader_reaped=true`, `group_gone=true`, `GONE`, `cleanup_errors=[]`.
- driver `driver-01` (RUN.py): exit **1**; PID 62166, PGID 62166; cleanup
  `leader_reaped=true`, `group_gone=true`, `GONE`, `cleanup_errors=[]`.
- first case `controller-positive-command` (controller): exit **0**; PID
  62170, PGID 62170, PPID 62166; cleanup `leader_reaped=true`,
  `group_gone=true`, `GONE`, `cleanup_errors=[]`.
- worker: PID 62173, PGID 62170, PPID 62170; `WAIT.json` exit 0,
  `reaped=true`, `owns_separate_group=false`.

The driver stdout ends with:

```json
{"b1_acceptance": false, "reason": "r1_actual_environment", "result_exit": 1, "status": "FAIL"}
```

`driver-01/ASSESSMENT.json` is `passed=false`, `actual_exit=1`,
`expected_exit=2`, `candidate_unchanged=true`, `f1_denials_passed=false`.
`launcher-01/ASSESSMENT.json` is `passed=false`, `actual_exit=1`.

### Exact stop point

The controller-positive controller completed and spawned its worker. The host
`execute()` check then compared the controller's observed environment with the
planned environment and raised `r1_actual_environment`. The only difference was
the macOS-added key:

```text
__CF_USER_TEXT_ENCODING = 0x1F5:0x19:0x34
```

All planned `HOME`, `XDG_*`, `TMPDIR`, `PATH`, `LANG`, `LC_ALL`,
`PYTHONDONTWRITEBYTECODE`, `PYTHONHASHSEED`, `UV_*` and `R1_DEADLINE_NS` values
matched. The failure occurred before `assess_shared_worker()`, so the host
worker-assessment seam was not dynamically reached. The controller's own
`denial_controls` ran successfully and wrote `F1-DENIALS.json` through the
controller payload store; the worker's `denial_controls` also ran and wrote its
record through the worker payload store.

Consequences in the evidence tree:

- `run-01/controller-positive-payload/worker-command/` contains
  `COMMAND.json`, `SPAWN.json`, `WAIT.json`; no `WORKER-ASSESSMENT.json` was
  written to the command store.
- no `run-01/controller-positive-command/PARENT-ASSESSMENT.json`;
- no `run-01/RESULT.json`; no `run-01/CANDIDATE-AFTER.json`;
- `run-01/CANDIDATE-BEFORE.json` and `driver-01/CANDIDATE-AFTER.json` are both
  byte-identical to `FROZEN-CANDIDATE.json`;
- only the `controller-positive-command` and `controller-positive-payload`
  case directories exist; no other case row was executed.

### Denial / ownership evidence actually observed

- `run-01/F1-DENIALS.json`: count 5, barrier_hits 0, os_spawns 0.
- `controller-positive-payload/F1-DENIALS.json`: count 5, barrier_hits 0,
  os_spawns 0.
- `worker-payload/F1-DENIALS.json`: count 5, barrier_hits 0, os_spawns 0.
- 3 records, 15 attempts, 0 OS spawns. The expected full batch was 13 records /
  65 attempts; the remaining records were not reached.
- controller `SPAWN-AUDIT.json`: `denied_probe=1`, `f1_denials=5`,
  `business_spawns=0`, `allowed_pure_children=1`.
- worker `SPAWN-AUDIT.json`: `denied_probe=1`, `f1_denials=5`,
  `business_spawns=0`, `allowed_pure_children=0`.

This dynamically validates the named denial-store seam for the driver,
controller and worker layers. It does **not** dynamically validate the full
host-assessment seam or the full 18-row/13-path/65-attempt contract.

## Agent audit self-checks and coordinator handoff

These are **agent self-checks only**. They are not coordinator independent
acceptance. The coordinator’s run is still pending.

### Self-check v1 — failed wrapper, preserved

`independent-audit-01`: wrapper **exit 1**, read-only child **exit 0**, stderr 0
bytes, cleanup `GONE`, `leader_reaped=true`, no cleanup errors. The wrapper’s
`passed=false`; the child’s `passed=true` covers only its own reported domain.
The wrapper failure remains a failure: it compared the child’s `sys.argv`
(script plus manifest) with the full interpreter argv and raised
`launcher_argv_representation_mismatch`.

- manifest `859d72d91199fb75c2d28d9bc05495d834d1f977a9ecf204f4752e4716730eef`;
- launcher `f13b5941593584c26e7177c0ba061d943583010ae80c1022c6df2f7fabf959c5`;
- child `54f015f9e22438ad4e3bbb2872bc6ce0f354106b15caa5ef61ea937556a771fa`.

### Self-check v2 — corrected wrapper run by the agent

`independent-audit-02`: wrapper **exit 0**, `passed=true`, child exit 0, stderr 0
bytes, cleanup `GONE`, `leader_reaped=true`, no cleanup errors. This is still an
agent self-check, not coordinator acceptance; it verifies the same failed batch
stop state and does not change any result.

- manifest `9aef426d732b16018cacfe8e0b16c33f38dde9e2820c321484d6265e0afd47d6`;
- launcher `3bdbca8e95871c7ee95b0a2fbbb55b206485abcfb759b1f8d783b89588eadd84`;
- child `2c02dd62e2540d5328ec1e6c9a4d2fc284c9d9e7a116121b755fbb9a70d30251`.

### Coordinator handoff v3 — unrun, O_EXCL, root-ready

The v3 wrapper and manifest are new O_EXCL artifacts and were **not executed**
by the agent. The wrapper creates `independent-audit-coordinator/` and refuses
an existing path. The v3 manifest records `coordinator_audit` as
`PENDING_INDEPENDENT_RUN`; only the coordinator’s run can supply independent
acceptance.

- `DELIVERY-MANIFEST-03.json` SHA-256
  `6a16a4bc7b459525316503bab764ef334c4874c7a019c4d4f46f34d8628d4fb2`;
- `AUDIT-LAUNCH-03.py` SHA-256
  `688052882cfc1d07c764a33c58b167a1668947853f8018a68f85375bb8d4a92e`;
- `AUDIT-FINAL-READONLY-03.py` SHA-256
  `5315df826c3e4a83637ff1e59fb8081a76d5929f5c3cce049e08251e5cb941fc`.

Coordinator command (run once, from the worktree root):

```text
cd /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12 \
  -I -S -B prompt-exports/v25-m1-recovery-r1-entry-20261112-04/AUDIT-LAUNCH-03.py \
  6a16a4bc7b459525316503bab764ef334c4874c7a019c4d4f46f34d8628d4fb2 \
  688052882cfc1d07c764a33c58b167a1668947853f8018a68f85375bb8d4a92e
```

Expected: exit 0, `passed=true`, evidence under
`independent-audit-coordinator/`, with `batch_status=FAIL_STOPPED_NO_RETRY`,
`failure_reason=r1_actual_environment`, 1 executed row, 0 completed rows, 3 F1
records / 15 attempts, and no R1/B1/M1 acceptance. A non-zero exit or missing
`passed=true` is a failed audit, not a batch retry.

## Immutability and scope

`IMMUTABLE-BEFORE.json` and `IMMUTABLE-AFTER.json` are byte identical
(`31f97039a3b6871635d1bfc7d1d35f8bf87570b6a3909893fe48fe6b082e3bb5`), 203
rows. The entry03 tree, its `independent-audit-01`, the sealed entry03 report,
and all older inputs remain unchanged. entry04 is the only new package.

No full/PG/Cargo/provider, original-eight-controls, R2, archive/restore or Git
write was performed. There was no staging, commit or push. The v1 and v2
manifests/audits are agent self-check artifacts; `DELIVERY-MANIFEST-03.json` is
the O_EXCL coordinator handoff manifest. The coordinator’s independent run is
still pending.

## Limits

- R1 entry controls did not complete; this is not a PASS and not a retry.
- The batch stopped at the first host environment comparison. The host
  `assess_shared_worker` seam and the full 18-row/13-path/65-attempt contract
  remain statically, not dynamically, verified.
- The `__CF_USER_TEXT_ENCODING` addition is the concrete cause of this stop; no
  source change was made in response to it.
- The earlier audit-hook order probe is recorded accurately: one stdlib
  `open('/tmp/r1-audit-order-test','w')` attempt was denied by the
  first-registered hook; no file was created. It was not repeated.
- The v2 and v3 audit wrappers are read-only, no-spawn stdlib audits under the
  original network guard; neither is a batch rerun or acceptance. The v3 wrapper
  remains unrun by the agent and is the coordinator handoff.

## Hash summary

| Artifact | SHA-256 |
|---|---|
| recovery plan | `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6` |
| R0 result | `1dcad1e48ad8cec5429309d0d82bcba0a88a1d9d5c90e5bb67189a041f16ec94` |
| sealed entry03 report | `9e0e5b0590dac2e6903965b0d53a5a5d963e44bae67582bb3e8e93994bd7eec8` |
| entry03 manifest | `75967be51e6f679511c4f6682c4f66788966ce4a2d547c6ac7451c9489e2689f` |
| source aggregate | `72838f344499a3f9ed0b70433043d85f9c3698acdbee2e7c93b7c2302f87079f` |
| `SOURCE-CANDIDATE.json` | `a229979e4d5ed8b195197214ced03d691d03cb9b713cb55291eca51e71427561` |
| `FROZEN-CANDIDATE.json` | `705b99cf0ff3346f119534fc10e768391ab9028862112158bbd58acb5241f1e9` |
| `FUTURE-CONTROL-CONTRACT.json` | `8e853a932238699249940df79c75e74f53c723490cc2294711f8690022a71366` |
| `IMMUTABLE-BEFORE.json` / `AFTER.json` | `31f97039a3b6871635d1bfc7d1d35f8bf87570b6a3909893fe48fe6b082e3bb5` |
| `test_b1_recovery_controls.py` | `20093f183c1dadcbde24f1221ea7983e1fe3947c6fa44cb08906845ff3a262fe` |
| `m1_b1_outer.py` | `7e8184bc634bb0a36b2dee92df053c9d7eb2cc95e1dc40dafacb0f77df388cf3` |
| `BOOTSTRAP.py` | `498bbc2fb39b457aad61a7b4a67aabb9b634f119d75b80c5d14adcfffaa10f8c` |
| `RUN.py` | `f338cb90bbdf48e0fd1db71a32e8dcd5f22c1cbd54fdd6881c614b518506e240` |
| v1 manifest (agent self-check) | `859d72d91199fb75c2d28d9bc05495d834d1f977a9ecf204f4752e4716730eef` |
| v2 manifest (agent self-check) | `9aef426d732b16018cacfe8e0b16c33f38dde9e2820c321484d6265e0afd47d6` |
| v2 launcher (agent self-check) | `3bdbca8e95871c7ee95b0a2fbbb55b206485abcfb759b1f8d783b89588eadd84` |
| v2 child (agent self-check) | `2c02dd62e2540d5328ec1e6c9a4d2fc284c9d9e7a116121b755fbb9a70d30251` |
| v3 coordinator handoff manifest | `6a16a4bc7b459525316503bab764ef334c4874c7a019c4d4f46f34d8628d4fb2` |
| v3 coordinator handoff launcher | `688052882cfc1d07c764a33c58b167a1668947853f8018a68f85375bb8d4a92e` |
| v3 coordinator handoff child | `5315df826c3e4a83637ff1e59fb8081a76d5929f5c3cce049e08251e5cb941fc` |
