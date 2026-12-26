# r18 full1 lane rebind — independent review
**FAIL**
blocking: [B01]

Date: 2026-11-18, Asia/Shanghai. Independent static review of `r18-full1-release-01` and `r18-source-refresh-01/qualification`. This report is not a signature, release authorization, production qualification, or B1/M1 acceptance. No PREPARE, ROOT-OWNED-VALIDATION, PG server, provider, carrier instantiation, launchd operation, or Git write was executed. The only repository writes are this report and its companion JSON.

Path abbreviations below are relative to the repository root:

- `REV` = `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`.
- `P` = `REV/r18-full1-release-01`; `L` = `P/lanes/full1`.
- `Q` = `REV/r18-source-refresh-01/qualification`.

## B01 — Live discovery accepts nonzero errno contrary to the adopted classifier

**Location:** `v25/harness/m1_b1_outer.py:527`, together with `:480`, `:792`, and `:818`. Contract: `docs/plans/v25-m1-b1-r18-guardian-discovery-plan-2026-11-17.md:39` (IDENTIFIED requires errno 0; EPERM/malformed observations are UNKNOWN). Coverage gap: `v25/tests/test_b1_discovery_controls.py:291`.

`discovery_state()` returns IDENTIFIED immediately when the shared observation's `state` is IDENTIFIED. That shared state, produced by `cleanup_identity_observation()`, checks complete size, matching PID and nonterminal status, but does not check `native_errno`. The new discovery layer consequently does not enforce its advertised errno-zero requirement. Unlike its TERMINAL and ABSENT branches, its live branch never inspects immediate errno.

Independent, in-memory controls constructed a real `BSDInfo` structure with PID/PGID 910123, matching requested PID, status 2, birth `[101,202]`, and returned/expected size 136. For each of errno 1 (EPERM) and errno 3 (ESRCH), the actual shared classifier and actual discovery helper produced:

```text
cleanup_identity_observation(...).state = IDENTIFIED
discovery_state(...)                   = IDENTIFIED
Guardian.observe_owned_group(...):
  registered = True
  unresolved = False
  groups[910123] = supplied identity
  evidence = observed-group-910123.json
```

The observation was injected by replacing only `cleanup_process_identity`; `Guardian.observe_owned_group`, `discovery_identity`, and `discovery_state` were unchanged. EvidenceStore was replaced with an in-memory dictionary. No process query, signal, filesystem evidence write, or production activity occurred in these counterexamples. Detailed input/output tuples are in the companion JSON at `facts.discovery_nonzero_errno_counterexamples`.

Minimal classifier reproduction:

```python
import ctypes, errno
from v25.harness import m1_b1_outer as o
v = o.BSDInfo()
v.pid = v.pgid = 910123
v.status = 2
n = o.cleanup_identity_observation(v.pid, v, ctypes.sizeof(v), errno.EPERM)
assert o.discovery_state(n) == 'IDENTIFIED'  # actual; contract requires UNKNOWN
```

This is a deterministic classifier/qualification defect, not a claim that Darwin produced this tuple during r17j or that r18 will necessarily encounter it. Native impossibility of this combination was not established; it cannot be dismissed as irrelevant while certifying the explicitly adopted fail-closed contract. The check presently admits it as ownership evidence without discovery debt. I therefore cannot certify the requested guardian invariant or recommend consuming the single retry.

A new reviewed revision should enforce the documented validity/errno predicate in the discovery layer and add full-size/live/nonzero-errno rejection controls, preserving the unchanged strict/shared functions. Do not patch this sealed package in place. The existing 18-control PASS does not close B01.

## Independent verification results

| Requested area | Result and evidence |
| --- | --- |
| Package closure | PASS: 16 unique seal members, exactly 17 files including SEAL-R18.json, no extras, missing files or symlinks. No preflight-*, run-*, FROZEN.json, ROOT-RELEASE.json, carrier-01 or I12-CALLER.lock in P. |
| Live package pins | PASS: all 281 path/size/SHA pin occurrences across package JSONs, covering 165 unique paths, matched live bytes and specified modes. All were rechecked unchanged before reporting. This includes STATIC-READ-PINS, PACKAGE-MANIFEST, INDEPENDENT-ACCEPTANCE-INPUTS, UPSTREAM-INPUTS and its direct receipt/authority pins. |
| Main source pins | PASS: outer payload 68,880 bytes / `0335feb4382a414fdca0d6076897e1c4be77fecfe0aa119544e0aaf90a2ac883`; worker payload 6,389 bytes / `3c757d7b18b0e2097876146589230bb9dd036f923ee9c3bc6949f532651e07ae`. External declaration and resource profile also match. |
| Python closure / historical argv defect | PASS: format `v25-b1-full-python-closure`, integer v=2; 21,916 bytes / `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03`; all 112 installed closure rows match. Both argv arrays, including bootstrap and payload source strings, equal their independently regenerated lists: outer 43/43 and worker 45/45 entries. Both outer and worker closure arguments, including the repeated arguments after `--`, use exactly `REV/r17h-source-refresh-01/qualification/PYTHON-CLOSURE-R17.json`, matching spec.python_closure. No r17g/r17f closure-path defect found. |
| Source identity | PASS: actual `b1_source_identity()` equals CANDIDATE-SOURCE.json in full: 751 files / `2f10c1cc09ac27816e01336ef5e8a678db7749b6568fb0ebb2ac754521a732d9`. Spec, SOURCE-RECHECK and ROOT-CANDIDATE-RELEASE agree. Compared with the pinned 750-file r17h baseline: exactly outer modified, discovery test added, 749 unchanged, zero removed. All 46 candidate loaded-closure paths are in the rechecked source set. |
| Guardian source change | Discovery-only diff, including explicit discovery debt reconciliation in cleanup. Old saved guardian is 59,615 bytes / `743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94`. `process_identity`, `require_outer`, `register_spawn`, shared cleanup identity/enumeration helpers, and argv/full-Python helpers remain source-exact. **FAIL for B01**, despite the otherwise correctly preserved paths. |
| Discovery controls | Actual exit 0, 18 named results, after canonicalizing the temporary evidence directory. Initial literal `/tmp` invocation exited 1 with `symlink_path` before controls; `/private/tmp/r18-review-discovery` is the same macOS temporary location and passed. No lane evidence was written. |
| Reserve | PASS: R=2,478,190,592; payload=168,787,968; metadata=2,309,402,624; sum exact; delta R=0. All 23 inventory writer calls were matched to current pinned AST calls. These are the supplemental capacity inventory's writers, not a claim that the whole guardian contains only 23 writes. |
| Reserve consumer | PASS: actual read-only `assert_production_reserve` call using r17i consumer/acceptance returned A=2,307,661,824, B=2,300,724,597, C=D=2,309,402,624, R_candidate=2,478,190,592. An audit hook denied filesystem mutations, subprocesses and sockets throughout this call. It loaded carrier definitions and derived an argv as required by the consumer; it did not call instantiate or execute a carrier. |
| External identity | PASS: explicitly bound `external_identity(external_binding=...)` is fully equal to Q/FORMAL-EXTERNAL-IDENTITY-R18.json, including metadata and restoration mappings: current device 16777229, previous 16777226, 1,443 transition files, 2,898 epoch rows, eight packages, 1,456 file records. No bare external_identity() derivation was used. |
| Combined qualification | PASS: isolated approved venv interpreter, read-only B1Inputs.capture with explicit external binding and full Python closure, followed by check(): source, Python and external objects all equal Q/FORMAL-B1INPUTS-CAPTURE-R18.json. Mutation/process/network audit guard active. 28 additional qualification-document pins matched. |
| R4 | PASS: receipt has current aggregate, check_count=1, run_prior_exact=true, inverse_whole_function_exact=true, duplicate_and_normalized_rejected=true. Independently extracted current functions and compared entire bytes to pinned W2AB/prior/inverse references; independently rejected all three altered/duplicated/whitespace variants. r4-rebind.py was read, not executed. |
| Static admission | PASS for checked literal/file predicates: no PENDING in active spec or UPSTREAM; candidate/run release booleans true; authority, reserve, predecessor, receipt, manifest, scanner and carrier-pin joins hold. PREPARE and validator literal dictionaries were parsed as data, never executed. |
| Git/cache/tools | HEAD `324ca7396b7f72ce5de8555766162bed618a630f`, actual branch `v25/m1-b1-closeout-2026-11-15`, matching spec. Read-only process snapshot found no blocked PG/build process. 125 approved cache packages, zero missing, 7,997 dependency files; cargo-home 0700. All required tool files readable and hashed. No tool build or PG binary executed. |
| Disk gate | PASS at last sample: free 16,953,790,464 − R 2,478,190,592 = 14,475,599,872 ≥ 13,958,643,712 (13 GiB); margin 516,956,160 bytes. Samples varied; lowest observed margin was 138,657,792 bytes. This is a time-specific observation, not a reservation. |
| Failed parent preservation | SEAL-R18.parent_run_01_untouched=true and r17j_mutated=false; all 16 r17j sealed package members still match their seal. No active executable/closure path points into its consumed run-01. The old saved guardian was only read for comparison. Full historical run-tree immutability since the failed attempt cannot be reconstructed from these declarations alone; it is not a launch dependency. No operation in this review wrote that tree. |

## Guardian semantics and coverage limits

The main race correction is localized and largely follows the plan: one observation when PID=PGID, separate leader observation otherwise, real terminal-leader birth/UID retained, bounded EMPTY enumeration plus killpg(0)/ESRCH before absence, explicit debts for unproved groups, and cleanup failure on unresolved debt. `reconcile_unresolved` only performs absence probes; it does not authorize a terminating signal. A registered terminal leader can still be processed by the unchanged CleanupTarget ownership checks. Literal UNKNOWN observations raise a contract error rather than becoming absence; cleanup debt failure makes `all_registered_gone` false and classification fail.

The 18 controls cover live/split/terminal registration, retained member proof, absent-group skip/debt, EPERM on the group-absence probe, generic short/zero/unknown identity rejection, PGID drift, four cleanup debt outcomes, and a real disposable child's arg-0/arg-1 terminal distinction. They do **not** demonstrate full-size live-identity rejection for nonzero errno (B01). The case named `pid-mismatch` actually injects `identity=None` and EPERM rather than constructing a mismatched PID. I separately exercised the real shared classifier with requested PID 124 and returned PID 123: it returns UNKNOWN and discovery preserves UNKNOWN. That labeling weakness is non-blocking independently of B01.

No assertion here claims the exact r17j native errno or failed PID is recoverable. The saved old source and investigation establish the reviewed code path; the original failed observation was not recorded.

## Non-blocking discrepancies and operational limits

1. **Stale plan pin.** The plan's pin-impact section lists outer at 68,879 bytes / `c829f292...`; actual adopted/released bytes are 68,880 / `0335feb4...`. The authoritative source aggregate, qualification, spec, embedded argv payload and every active pin consistently use the latter. The old plan pin is not an executable input.
2. **Historical references exist.** The literal statement “nothing references r17j run-01” is not true of metadata: R18-DELTA and ROOT-ADOPTION campaign_retry.retry_of and LITERAL-SPEC.campaign_retry_of name it. These are explanatory retry provenance, not paths used to load a closure or write runtime evidence. Runtime roots point to fresh r18 run-01.
3. **Legacy carrier opportunity.** CARRIER-TEMPLATE.opportunity and LANE-RELEASE-FIELD-CONTRACT.production_opportunity retain `C01-FULL1-REPLACEMENT-02`, not the user-authorized `C01-R18-FULL1-RETRY-01`. The reviewed direct validator launches spec.argv and never reads either opportunity field; its PREPARE checks only the carrier pin joins. This is irrelevant to that direct launch, but the sealed carrier metadata must not be presented as authorization for the new retry. No carrier route was approved by this review. Existing older carrier caller/closure references likewise do not replace the direct spec's verified closure.
4. **Directory mode hygiene.** Package root and owner-home are 0755; owner-home cache/config/data are empty and 0700. Sealed files retain their pinned modes (0600 for package files). The extra private-directory hygiene check fails, but neither PREPARE nor the direct validator requires owner-home/package-root mode 0700, so this is not a demonstrated launch failure.
5. **Fresh runtime conditions remain fresh.** Exact owner environment is the 14-key spec environment; worker environment adds only the guardian-root key. The direct validator requires exact environment equality. A future invocation, free-space/process state, OS sandbox ability probe, newly emitted freeze/release envelopes, scheduling, provider/PG behavior and runtime acceptance were not certified. The sandbox-exec probe was not executed in this static review; its executable bytes were read and hashed. No claim that PREPARE or FULL1 actually passed is made.
6. **Reserve scope.** The successful consumer check validates the adopted forward-budget arithmetic and pinned implementation, not an empirical measurement, mathematical sufficiency proof or new capacity qualification. The historical 23-call supplemental writer inventory is unchanged; discovery adds guardian evidence paths and is not literally a zero-write change across all source files.
7. **Proposal versus adoption.** Q/QUALIFICATION-REBIND-R18.json retains proposal status PENDING_INDEPENDENT_AND_ROOT and false acceptance flags; the active root adoption/candidate/lane declarations supersede its proposal status. The active-spec/UPSTREAM PENDING test passes. I did not independently recreate the historical authority decision; this review itself remains FAIL and grants none.

## Disposition

Do not consume `C01-R18-FULL1-RETRY-01` on the strength of this review. B01 prevents certification of the promised discovery classifier despite correct package rebinding and passing supplied controls. Preserve the sealed package and consumed parent. Any fix needs a new source identity and corresponding qualification/argv/pin/seal review; no fix or package mutation was performed here.

The companion JSON records recomputed hashes/counts, the exact classifier counterexamples, pin checks, command descriptions, and explicit non-claims. Neither report signs or accepts B1/M1.
