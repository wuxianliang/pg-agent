# v25 M1 B1 r17h prefix execution result

Date: 2026-11-17
Revision: `r17h-source-refresh-01`
Status: `DIAGNOSTIC_PREFIX_ONLY_NOT_ACCEPTANCE` — the single r17h prefix attempt is
consumed. This is **not** a PASS, not prefix acceptance, and not retryable.
B1 remains UNVERIFIED; M1 remains INCOMPLETE.

## Authorization and launch

Root explicitly authorized the single execution
(`ROOT-PREFIX-R17H-EXECUTION-AUTHORIZATION.json`, 1,360 B,
`f1ec8196a6dcc5ab7dc285f26a815a873247ddfd72c1e3f8ca345c9ea3b19299`), one-shot and
retry-forbidden, pinning release `3504fadb…` and confirmation `655b2ce4…`.
FULL1, FULL2, production, and Git mutation remained unauthorized.

`RUN-PREFIX-R17H.py` launched exactly one validator run
(`ROOT-OWNED-VALIDATION.py --root-release-sha256 3504fadb… PREFIX_ONLY`) with the
14-key pinned environment. The lane created `run-01/owner` and `run-01/guardian`
once; no second attempt was made.

## Terminal

| Item | Value |
|---|---|
| Wrapper exit / elapsed | `2` / 4,353.846 s |
| Wrapper label | `PREFIX_FAILED` (coarse `exit != 0`; see below) |
| Canonical terminal | `DIAGNOSTIC_PREFIX_ONLY_NOT_ACCEPTANCE` |
| Reason | `b1_a2_memory_prefix_stop` |
| Sealed prefix commands | 278 |
| Compile-prefix commands | 23 (`74295174ef2d2295…`) |
| A2 / A3 seals | `0dad4f4429991df6…` (20,450 B) / `c299f598ef4c5974…` (90,307 B) |
| Stderr | 0 B |
| First failure | `null` |
| A4 / PG started | No (`a4_started=false`, `pg_completed=false`, `fixture_launch_attempted=false`) |
| PG owner disposition | `RETURNED_UNUSED` |
| Cleanup | `group_gone=true`, `leader_reaped=true`, `errors=[]`, `abort=false` |

The suite reached its designed prefix boundary: it asserted exactly 278 prior
commands, the 23-command compile prefix, both A2/A3 seals and boundaries, the
`prior-after-a4-before` observation, and the absence of all four A4/PG markers,
then wrote `b1-a2-memory-prefix.json` and raised the expected
`b1_a2_memory_prefix_stop`. The wrapper's `PREFIX_FAILED` is therefore a label for
exit 2, not evidence of a business failure or a pass.

## Resource envelope (4,753 guardian samples)

| Metric | Observed | Limit |
|---|---:|---:|
| Peak owned RSS | 3,366,780,928 B (3.13 GiB) | 4,294,967,296 B |
| Old 3 GiB ceiling | **exceeded** by 145,555,456 B | 3,221,225,472 B |
| Peak scratch | 4,676,038,656 B | 5,905,580,032 B abort |
| Peak tree entries | 32,579 | 250,000 |
| Minimum free | 15,255,773,184 B | 13,958,643,712 B start floor |
| Registered groups (max) | 282 | n/a |

The 4 GiB amendment was necessary for this prefix: the observed peak exceeded the
former 3 GiB ceiling, while remaining 927,886,368 B below the 4 GiB limit. No
resource, cleanup, or evidence error was recorded.

## Pins

| Artifact | Size | SHA-256 |
|---|---:|---|
| `PREFIX-R17H-RESULT.json` | 98,832 | `bb6f655ee24fabdfa75e007bf4b414045cf3325e5dd1f1cc963f830e1c06d195` |
| `PREFIX-R17H.stdout` | 25,821 | `e6e20e90286dd5d55e6bbdb0b51a1582e8a79c23ad2c2edc0163754f17230b3f` |
| `PREFIX-R17H.stderr` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `lanes/prefix/run-01/owner/completion.json` | 249,871 | `5c99e8bbcbc50d70d7135fdbda4b1965d9e7961e0389bd945fc30245603d7899` |
| `lanes/prefix/run-01/owner/command-result.json` | 77,711 | `fa37e0443d951836f51c25192caa76c84f59b1f2fdb1f65a8212b2f6eebec5cf` |
| `lanes/prefix/run-01/guardian/outer-result.json` | 152,651 | `936ac2cdfd75f63cec5b0ebed9cd43a27f784999192a6bf915e28e26227d121f` |
| `.../batch/b1-a2-memory-prefix.json` | 10,801 | `a482bc353847860300b3b7f33028fc9fd5f445b54e5e82c31bb7aded35c9ffa1` |
| `.../batch/b1-phase-facts/compile-prefix.json` | 123,503 | `74295174ef2d2295072ffd09e978b51c7a7c5db153c273e645db68bf41a530bc` |
| `.../batch/b1-inputs-after.json` | 1,214,480 | `b91f73ff332bc13f9f97bb15df762dd559082e726b9747d6478a0175ce08dd3c` |

## State and next gate

The r17h prefix opportunity is consumed; retry is forbidden and no replacement
opportunity is allocated. No provider, carrier, launchd, or Git write occurred;
HEAD remains `324ca7396b7f72ce5de8555766162bed618a630f`.

The diagnostic evidence still requires an independent resource/cleanup audit and
a root acceptance decision. FULL1 remains locked behind that acceptance plus a
separate root dispatch; FULL2 remains locked behind a fully accepted FULL1.
