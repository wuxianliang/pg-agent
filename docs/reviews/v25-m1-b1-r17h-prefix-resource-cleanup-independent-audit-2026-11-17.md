# r17h prefix independent resource and cleanup audit — 2026-11-17

Verdict: **FAIL**. Recommendation to root: **Does not support acceptance while blocking findings remain.**

This is an independent audit, not prefix acceptance. `root_acceptance: false`. The auditor did not implement or execute the consumed prefix. No retry, replacement, FULL1/FULL2 work, provider call, PG start, carrier creation, launchd mutation, network operation, or Git write was performed. Existing evidence and orchestration plan were not edited.

Generated: `2026-11-17T04:52:30.036493+00:00`.

## Reproducible commands and exits

The following script is read-only: it reads evidence and host state, emits JSON on stdout, imports no project code, and exits 1 for an audit FAIL. It does not execute the target or write files.

```sh
/opt/homebrew/opt/python@3.14/bin/python3.14 -B /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/AUDIT-PREFIX-R17H-RESOURCE.py
```
Exit: **1**; stdout 4,559,648 B; stderr 0 B. SHA-256 of exact JSON stdout: `598ff1b8e4892e306ef296a88ac302e3243cf254e96c0efffe398e3fa10d2add`.

The stdlib artifact writer captured that stdout unchanged and created this report and the JSON using `os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)`. The script was created the same way. No existing file was overwritten. Preliminary inspection used RepoPrompt read_file/file_search and read-only `python3 -B -` JSON/metadata inspection heredocs; successful shell inspections exited 0. One tool-routing attempt failed before any tool executed; one ignored-path search returned no files and was replaced with direct read-only inspection. All substantive computations are reproduced in the script.

The script ran these exact host commands (no optional Git locks):

```sh
/bin/ps -axo pid=,ppid=,pgid=,lstart=,comm=
```
Exit 0; stdout SHA-256 `aa1b3dd691bc34a9f325fbe60bb02274551a394572d849d4c691738a938058a7` (84199 B); stderr 0 B.

```sh
/bin/launchctl list
```
Exit 0; stdout SHA-256 `d4d2c23e6364f9535ac78bc7d1f9842988af032c4bb76ddc7f101b5476274c73` (17215 B); stderr 0 B.

```sh
git --no-optional-locks rev-parse HEAD
```
Exit 0; stdout SHA-256 `b75e819859d2811974832e31122c87b97b9c7dad5a65e2d65267b793f79398bb` (41 B); stderr 0 B.

```sh
git --no-optional-locks status --porcelain=v1 --untracked-files=all
```
Exit 0; stdout SHA-256 `130ea0206ca16015834b9a86207cf62709c009523e0b2ece5ba99a83a93dd01e` (123074 B); stderr 0 B.

```sh
git --no-optional-locks reflog -4 '--format=%H %gI %gs'
```
Exit 0; stdout SHA-256 `756528a2ff634f2fbe789fef3dcb2973e917f1d140a1ef1984d3fec20bf19bd3` (348 B); stderr 0 B.

## Resource recomputation

Enumerated every file in `guardian/heartbeats`: exactly `000000.json` through `004752.json`, with strictly increasing monotonic timestamps. Computed max/min directly from raw JSON scalar fields, not `outer-result.json` or published summaries. All 4,753 raw sample paths, hashes, sizes and modes are recorded in the JSON. RSS fields are bytes; the fourth column of each `observed_owned` row is KiB. Registered groups are cumulative registrations, not concurrent live groups.

| Metric | Recomputed | Claimed | Limit |
|---|---:|---:|---:|
| Samples | 4,753 | 4,753 | 4,753 |
| Peak owned RSS (B) | 3,366,780,928 | 3,366,780,928 | 4,294,967,296 |
| Peak scratch (B) | 4,676,038,656 | 4,676,038,656 | 5,905,580,032 |
| Peak tree entries | 32,579 | 32,579 | 250,000 |
| Minimum free (B) | 15,255,773,184 | 15,255,773,184 | 13,958,643,712 |
| Maximum registered groups | 282 | 282 | n/a |

The 3 GiB threshold was exceeded by **145,555,456 B**. Recorded owned peak remained **928,186,368 B** below 4 GiB. Even the directly summed serialized process rows, excluding the missing parent component, peak at **3,349,905,408 B**, so the 3 GiB exceedance is independently real. The 2026-11-16 amendment explicitly covers owned and inner 4 GiB sampled RSS and requires a fresh changed-candidate prefix; the frozen budget and guardian capability both use 4,294,967,296 B.

Inner command resources: **1,235 samples across 278 files**, peak **475,922,432 B**, all limits 4,294,967,296 B. Start-free floor is 13,958,643,712 B; the amendment's run floor is 8,589,934,592 B. The measured minimum exceeds both. Scratch abort is 5,905,580,032 B, not the separate 6 GiB maximum.

**Aggregation limitation / blocker:** Guardian source sums known processes UNION live foreground parent, but serializes observed_owned only for known processes. The parent RSS is not independently recorded in those rows. Max/min of owned_rss_bytes is reproducible, but the complete per-process aggregate cannot be reconstructed independently from the serialized rows. Sampling cannot establish between-sample maxima.
The omitted component ranges from 16,793,600 to 252,641,280 B. This is not interpreted as an envelope breach; it prevents a complete independent per-process reconstruction. Under the requested fail-on-ambiguity rule it remains blocking.

## Cleanup and prohibited actions

Recorded cleanup: owner group `GONE`, group_gone=True, leader_reaped=True; guardian abort=False, errors=[]; PG owner `RETURNED_UNUSED`. All 278 command terminals and raw owner results were checked, including pinned nested result bytes. 282 registered-group terminal records were checked.

Current exact PID/PGID matches: `[]`. Current relevant launchd labels: `[]`. The audit only ran `launchctl list` and read existing plist bytes; it did not create or alter jobs. Current absence is a point-in-time observation; historical conclusions are based on the retained launch/terminal records.

Recorded temporary cwd `/private/tmp/v25-a1-cwd-f9tdtgdi` exists now: `False`. The run directory retains only owner and guardian top-level directories, with 28,164 evidence/build files, 4,585,897,105 logical bytes. These intentionally retained files are not surviving processes or an uncleared temporary cwd. Regular executable artifacts use 0700 and ordinary evidence files use 0600. **Four retained journal directories have group/other bits and remain a blocking privacy/mode finding:** `journals/250` is 0750, `journals/251` is 0701, `journals/252` is 0777, and `journals/753/new` is 0755 (all relative to `run-01/guardian/batch`). These may be intentional test fixtures, but this audit does not infer an exemption or reconcile the discrepancy away. Their permissions were not changed. The machine report records these exceptions under `evidence_privacy`; its artifact bytes are unchanged.

The no-PG/provider check inspected the actual wrapper arguments, pinned 14-key environment, all 278 raw command argument/environment records, fake UI mode, offline cargo settings, denied INET guard canaries, null fixture-runtime fields in all heartbeats, RETURNED_UNUSED, and the exact four absent marker paths. A filename containing A4 (for example a compiled/local test) is not treated as the formal A4/PG launch marker. No real provider or server launch was found in this evidence; this is not a host-wide historical network trace.

## Attempt and boundary integrity

Exactly one lane run directory (`lanes/prefix/run-01`) and one prefix execution authorization were found. The authorization is one-shot and retry-forbidden; completion records one attempt. Earlier opportunity-allocation documents refer to the already consumed r17h replacement for r17g, not a second r17h execution. No later retry authorization was found.

Exit is **2**, stderr **0 B**, first_failure null, terminal **DIAGNOSTIC_PREFIX_ONLY_NOT_ACCEPTANCE**, reason **b1_a2_memory_prefix_stop**. Wrapper `PREFIX_FAILED` is not business PASS. The audit recomputed canonical command-document digests, verified the ordered bijection to both 278-entry A2/A3 seals, recomputed the first-23 compile order digest and compared the compile checkpoint plus its 345 evidence references.

- `B1.REGRESSION.A2.json`: 20,450 B, SHA-256 `0dad4f4429991df6e976d8181a37dd46b6fc41b1082c9b80f7451f17ac4419f4`.
- `B1.REGRESSION.A3.json`: 90,307 B, SHA-256 `c299f598ef4c59745d18ae123e30139fe986c336f927e082b8eef9a5ca7597cf`.

The final observation is `prior-after-a4-before`, commands=278, ordered after prior-begin/prior-end. `a4_started`, `pg_completed`, and `fixture_launch_attempted` are false. These four exact paths are absent:

- `pg-fixture-launch.json`
- `b1-pg-runtime-admission.json`
- `b1-formal-candidate-evidence.json`
- `b1-phase-facts/a4-begin.json`

## Evidence integrity and Git

All nine expressly published result/stdout/stderr/owner/guardian/batch artifact hashes, sizes and 0600 modes pass. Fresh freeze, release, execution authorization, preparation confirmation and execution-time pins were checked. All eight later signed controls and eight signed mirror copies pass their signed-verification pins.

The historical evidence index itself still matches `VERIFY-R17H-RECEIPT.json` (52 unique entries): no evidence of silently dropping entries or rewriting the index. However, **eight indexed live prefix files no longer match the index pins**. The index predates signing/repair and is not a complete post-run manifest. Later signed pins pass, but that does not make these historical pins match. Per instruction, the mismatches remain blocking; no index was rewritten.

| Indexed file | Expected size / SHA-256 | Actual size / SHA-256 |
|---|---|---|
| `lanes/prefix/LANE-RELEASE-FIELD-CONTRACT.json` | 2138 / `ee0a5981717226d7bd8daa2bbbd686679fe0e83c935a47fb614b135afb42f697` | 2134 / `b86d89cf1b243ec82b2ea920772fb5be443982e944c54481d0c319f6770f8935` |
| `lanes/prefix/LITERAL-SPEC.json` | 125509 / `a4f8be8a8d6f85725ab367849b0f6a8a48fe4252bc6512c368576ce33d9de692` | 125910 / `a25be9766158f35b4184fa406eda0857c58eed9bfb2ed0832d7842f3df7189aa` |
| `lanes/prefix/PACKAGE-MANIFEST.json` | 6854 / `8fbf860a1843cc49be39500e0bbeca5511ac71b8f48c4e4492aebcdd1bfdaec2` | 6854 / `21dc529ef6ba583612189a33602583c3862305bb464f779978fc197f970a1e18` |
| `lanes/prefix/RESERVE-ADMISSION.json` | 2085 / `0c8f4951b701319ff31a9c3db3faee640b1fa0d50e6deeada4f7be36b2f04c53` | 2056 / `0d5a7fb124b9b668dc6f8ce72f1e9f12eefe1039dc153da1cbcc53a357f436b6` |
| `lanes/prefix/ROOT-CANDIDATE-RELEASE.json` | 1996 / `f1758c2c4beb699437f574ff5e51ab98f30a536b8ec2deb045d06cb25a768eb8` | 1992 / `bd2ba34f5af9cda1937ee2b4b01871fdc337ea7f145d5fdd230815ff086862a2` |
| `lanes/prefix/ROOT-OWNED-VALIDATION.py` | 15841 / `098d094a55b825f2480db186ff2ca3dbd1e86487a10d113b2136da3db4b1fb86` | 15841 / `f59f558ae0dd1c48d3c2b13c492dc47f92da5bfc9d62871b2b502795c86879c4` |
| `lanes/prefix/ROOT-OWNER-LAUNCH.json` | 1202 / `fba82afd9b2d79e3352d5e102008991c826e9ac06777c4e9ce998d2e2473aa80` | 1202 / `df898d1a36acbe8c9170dbc3a7ee5e16450183a9532d96019b8547cb94e52a32` |
| `lanes/prefix/UPSTREAM-INPUTS.json` | 3576 / `ced4ee13336459ac3c4ed60785eabf53f96f978988134a990e37f240a3d4fe56` | 3572 / `2167ff4f06ad74409385d45619de2f2e1c14fb4f5cc37a583631e62aeaf51dc2` |

HEAD remains `324ca7396b7f72ce5de8555766162bed618a630f`, and the Git HEAD file pin passes. **The Git index does not match the pre-run INPUT-PINS pin**. This audit did not write Git and does not attribute the prior change to a particular actor or command. Thus the requested no-Git-mutation assertion is not established.

```json
{
  "differences": {
    "sha256": {
      "expected": "77a975953e2557003c2dac8b4d529a5c9d6a493b53a651b4b9ba715bd29c66c3",
      "observed": "bdde8de021fa9950630db1e7f02d7e02562c45061c0316df4c1181ef7a01313a"
    },
    "size": {
      "expected": 206036,
      "observed": 206185
    }
  },
  "path": "/Users/wxl/Projects/pg-agent/.git/worktrees/rp-worktree-v25-m0-baseline-68610da6-7baf963d/index"
}
```

During the read-only audit, all 32,733 pre-existing revision entries retained dev/inode/size/mode/mtime/ctime; none disappeared or changed. Historical complete deletion/mode history cannot be inferred from a sparse index, but all explicitly audited runtime references and all heartbeat sequence entries remain present. No existing evidence was deleted or chmodded by this audit.

Later-added untracked audit/review files already present when inspected (separate from this audit):

- `docs/reviews/v25-m1-b1-r17h-freeze-execution-reconciliation-review-2026-11-17.md`
- `docs/reviews/v25-m1-b1-r17h-numeric-freeze-package-independent-review-02-2026-11-17.md`
- `docs/reviews/v25-m1-b1-r17h-numeric-freeze-package-independent-review-2026-11-17.md`
- `docs/reviews/v25-m1-b1-r17h-numeric-freeze-reconciliation-appendix-independent-review-2026-11-17.md`
- `docs/reviews/v25-m1-b1-r17h-source-refresh-independent-review-2026-11-17.md`

Revision top-level files absent from the older static index are separately enumerated in JSON under `evidence_integrity.unindexed_revision_top_level`; these include execution/preparation/signed-verification receipts and the new audit script. They were not inserted into the historical index. The only new files from this audit are the JSON, this Markdown report, and `AUDIT-PREFIX-R17H-RESOURCE.py`, all created with O_EXCL and mode 0600.

## Per-check result

| Check | Result |
|---|---|
| `index_bytes` | PASS |
| `index_current_pins` | FAIL |
| `signed_pins` | PASS |
| `heartbeat_recompute` | PASS |
| `resource_envelope` | PASS |
| `old_3gib_exceedance` | PASS |
| `owned_aggregation_complete` | FAIL |
| `inner_envelope` | PASS |
| `pin:PREFIX-R17H-RESULT.json` | PASS |
| `pin:PREFIX-R17H.stdout` | PASS |
| `pin:PREFIX-R17H.stderr` | PASS |
| `pin:lanes/prefix/run-01/owner/completion.json` | PASS |
| `pin:lanes/prefix/run-01/owner/command-result.json` | PASS |
| `pin:lanes/prefix/run-01/guardian/outer-result.json` | PASS |
| `pin:lanes/prefix/run-01/guardian/batch/b1-a2-memory-prefix.json` | PASS |
| `pin:lanes/prefix/run-01/guardian/batch/b1-phase-facts/compile-prefix.json` | PASS |
| `pin:lanes/prefix/run-01/guardian/batch/b1-inputs-after.json` | PASS |
| `execution_binding` | PASS |
| `single_attempt` | PASS |
| `diagnostic_terminal` | PASS |
| `sealed_commands` | PASS |
| `compile_prefix` | PASS |
| `seals` | PASS |
| `boundary_no_a4_pg` | PASS |
| `cleanup_receipts` | PASS |
| `current_processes` | PASS |
| `carrier_launchd` | PASS |
| `scratch_residue` | PASS |
| `evidence_privacy` | FAIL |
| `no_pg_provider_launch` | PASS |
| `head` | PASS |
| `git_no_mutation` | FAIL |
| `audit_readonly` | PASS |

## Blocking findings and recommendation

- `index_current_pins`: Eight current prefix controls differ from historical index pins.
- `owned_aggregation_complete`: Serialized raw process rows omit the live foreground parent RSS component.
- `evidence_privacy`: {"file_modes": {"0o600": 27974, "0o700": 190}, "nonprivate": [{"mode": "0o750", "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/run-01/guardian/batch/journals/250"}, {"mode": "0o701", "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/run-01/guardian/batch/journals/251"}, {"mode": "0o777", "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/run-01/guardian/batch/journals/252"}, {"mode": "0o755", "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01/lanes/prefix/run-01/guardian/batch/journals/753/new"}]}
- `git_no_mutation`: Current Git index bytes/size differ from pre-run INPUT-PINS.

**Does not support root acceptance while these discrepancies remain unresolved.** This FAIL concerns auditability/integrity; the sampled resource extrema themselves match the report and are below 4 GiB, and observed process cleanup passes. Root acceptance remains a separate orchestrator decision. No retry or later lane is authorized by this report.
