# r17h independent resource/cleanup audit — final addendum 02

Generated: 2026-11-17T05:03:46.390409+00:00

**Final amended verdict: PASS. Blocking: []. Root acceptance: false.**

This addendum applies root's clarification of the governing criterion only. It introduces no new checks and changes no factual finding from the original audit or addendum-01. Those artifacts, the underlying evidence, and the orchestration plan remain unchanged.

The governing document is docs/reviews/v25-m1-b1-rss-4gib-amendment-2026-11-16.md. It states verbatim:

> Sampling remains a sampled-RSS control, not a hard allocation limit or a guarantee between samples.

The owned domain includes the live foreground parent, and the accepted comparison is **RSS <= 4,294,967,296 B**. Root has withdrawn the additional continuous-bound condition from the preceding follow-up. I read the amendment the same way: absence of a between-sample guarantee is an explicitly approved limitation, not an additional acceptance criterion.

| Retained sampled fact | Value |
|---|---:|
| Raw heartbeat samples | 4,753 |
| Samples within the inclusive 4 GiB limit | All 4,753 |
| Peak owned RSS, already including foreground parent | 3,366,780,928 B |
| Limit | 4,294,967,296 B |
| Margin | 928,186,368 B |

The sole addendum-01 residual, owned_aggregation_complete / BETWEEN_SAMPLE_BOUND_UNPROVEN, is now **NONBLOCKING_APPROVED_SAMPLED_CONTROL_LIMITATION**. The complete recorded aggregate already includes the parent; its omitted serialized per-process projection must not be added again. No continuous bound is proven or claimed, and no claim about unobserved between-sample peaks changes.

The other three dispositions remain unchanged: the historical static index is a documented superseded-stage deviation, the journal modes are intentional non-sensitive negative-test fixtures under private parents, and the Git index mismatch is a post-run cache-refresh observation without staged/tree/ref change. Their evidence, qualifications and limits remain exactly as recorded in addendum-01. The machine addendum carries forward all four observation objects verbatim.

This was a document-only operation using python3 -B with the Python standard library: read the amendment and addendum-01, retain its observations, and exclusively create the two requested files using O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW, mode 0600. No target was rerun; no new runtime checks, network, provider, PG, carrier, launchd, FULL1/FULL2 work, or Git write occurred.

**Recommendation:** the independent audit now supports a separate root acceptance decision for the consumed prefix under the approved sampled-RSS criterion. This audit PASS is not root acceptance, a business PASS, B1 release, M1 completion, or authorization for a retry or later lane. **root_acceptance remains false.**

Predecessor JSON SHA-256: d5932d242927d8dbcb7f98047c54a7bfa390a492a063b9533d05a9c0c8bbcbf3

Governing amendment SHA-256: 1772a81e989a0a49b3e5822258107b0369810330199d2f31c20969617388477d
