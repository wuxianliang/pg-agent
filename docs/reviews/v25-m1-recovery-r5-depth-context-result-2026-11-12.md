# R5 depth-context focused reproduction — setup failure

**FAILED / HOLD.** One controller and the A probe were launched once. The first actual monitor failure stopped the run; B/C are UNRUN. There are **zero captured depth observations**. This delivery neither confirms a threshold nor establishes a source repair. SOURCE_READY is false; B1 UNVERIFIED / M1 INCOMPLETE / PG NONE_NOT_ACQUIRED. No retry, formal source change, full, Cargo, provider, archive or Git write occurred.

## Exact setup and failure

Private root: `prompt-exports/v25-m1-recovery-r5-depth-context-20261112-01/`. Frozen manifest SHA `4b2ae247bc911363a6e023ff81ff015dbf7f5c2ac9d49b9fa6c8b2436946ba25`. Root/binding, branch `v25/m0-baseline`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`, source743/`656e59b95e595c6a6d6c76e4d93ccdb53f235890355d0f165d92fd0b121969fa`, and the explicit135-file closure were checked before execution.

The private launcher incorrectly wrapped the **monitor-owning controller** in `/usr/bin/sandbox-exec -p POLICY`; A was also wrapped. Exact POLICY (no trailing newline):

```text
(version 1)
(allow default)
(deny network*)
```

`CONTROLLER-PLAN.json` and `owner/planned.json` preserve the complete executed controller command, including unchanged no-site R1 `-c` bootstrap, root/payload size/SHA/layer and all launch-supplied clean environment values. `A-PLAN.json` and `run-A/planned.json` preserve the complete A command: guard → approvedvenv `-I -B` → PROBE.py → context A / payload size10194 / SHA `94b460dc91d760631a8ee55e0a812ba6fc19b05b8d5409ffecb5df95a120bec1`. The planned A interpreter is `/Users/wxl/Projects/pg-agent/.venv/bin/python`. Actual Popen argv and duplicate encoded intent are in each original finite-owner intent file; planned structured and encoded forms were checked with the unchanged scanner before Popen. All cwd values were the bound physical root. Controller bootstrap-observed cwd/environment match the plan. A's child-observed interpreter/argv/environment/birth and payload entry are **NOT_CAPTURED**; launch-supplied values are not relabeled as runtime observations.

Actual callsite: `CONTROLLER-v3.py:14` calls the unchanged `owned_b1_command`; `v25/harness/m1_b1_process.py:298` calls `sample`, line95 calls `ps_snapshot`, and line40 attempts `subprocess.Popen(['/bin/ps','-axo','pid=,ppid=,pgid=,rss='], env={'PATH':'/usr/bin:/bin','LANG':'C'}, stdin=DEVNULL, stdout=PIPE, stderr=STDOUT)`. `run-A/terminal.json` records `monitor_failure={operation:ps.spawn,error_class:PermissionError}` / `resource_reason=b1_resource_monitor_failed`. No successful inner resource sample was captured. Native errno/message were not retained by the original failure schema; they are not invented. The setup placed the finite monitor inside the guard; this differs from the original proven route whose finite owner stays outside the guard and launches guarded probe children. No broader sandbox or Python-depth conclusion is drawn.

A exited -15 after68774417ns, with zero retained stdout/stderr bytes. The unchanged finite owner sent SIGTERM to PGID71409; its signal event separately records a `cleanup.signal_members` MonitorFailure while trying to use PS. Final cleanup nevertheless records leader_reaped=true / group_observation=GONE / group_gone=true / cleanup_errors[]. These distinct facts are preserved without hiding the failed member observation. Controller assertion at line17 then exited1; its raw747-byte traceback is `owner/stderr`, SHA `fd79e2a4727aea7d8e1446b508997e190bbc838379f7bcb6eba4d98290b51f7f`. No depth frame/status/phase/inputSHA rows were emitted. B/C directories are absent. No three-context delivery or actual semantic threshold comparison exists.

## Original process, resource and cleanup evidence

Foreground owner PID/PGID71343, PPID67491, birth[1794498987,349229]; controller PID/PGID71404, PPID71343, birth[1794498990,353580]. Controller birth/identity come from its original bootstrap stdout. A's original spawn identity is PID/observedPGID71409, owner71404; birth NOT_CAPTURED. `TOOL-TERMINAL.json` preserves tool session89032 actual exit1 and returned text. The private owner recorded controller elapsed1610182917ns, exit1, no outer monitor/resource error, leader_reaped=true / GONE / cleanup_errors[]. No independent owner-group disappearance claim is added.

The original outer owner recorded4 samples: max controller-group RSS296501248B, max private scratch12632064B, min free23931924480B. A's inner samples are empty. These cover only this failed setup and do not establish A runtime/resource acceptance. Original finite-owner limits remained15s child /240s controller, 8GiB free, 2GiB group RSS, 32MiB output and original scratch policy; the private1800s total deadline and additional128MiB evidence allocation cap were retained. No limit/counter/recursion setting or scanner was changed.

## Preservation and next scope

`BEFORE.json` and original `OWNER-AFTER.json` are byte-identical:12423858 bytes / SHA `fd16f9bc26f1985ba70ea7fac31c66110156ab12ceda248b204f31eda5ffedeb`. They cover source743,174 explicit protected file pins (profile/provenance/historical observations/disassembly, closure, coordination log, sealed full report/inventory/terminals, static package and13 members), exact closure membership/interpreter link, binding/HEAD, and31439 typed metadata rows for both old full scopes. Old-scope payloads outside these explicit hashes were not re-read as a new failed-audit framework. A final read-only comparison before seal matched. Frozen sources/profile/oracle/vectors, old failures, coordination log and static package remain unchanged. The original full's specific failed shape/depth/acceptance remain NOT_CAPTURED; the 9995-vs-9997 hypothesis is still unmeasured.

Two append-only preparation corrections were retained before freeze: use original cleanup `leader_pid` field; support packed branch refs after a pre-freeze FileNotFoundError for a nonexistent loose ref. No business probe had run at either correction. Original helper versions, PREPARATION records and failure summary remain. No helper was rewritten after freeze.

Root will inspect this exact invocation and original finite-owner route. Any further execution requires separate authorization for a **new private runtime**, with the existing finite owner outside the OS guard and only probe children inside. No current retry or source correction is proposed as ready. Entry-context repair proposal is deferred until actual A/B/C measurements; frozen21 qualification facts, R1 defaults, original8 controls and full284 obligations remain strict. This report and `DELIVERY-MANIFEST.json` are a failed delivery only, not an independent audit or product acceptance. **STOP / HOLD.**
