# B1 sampled-RSS 4 GiB amendment — 2026-11-16

Amendment ID: `M1-ADJ-B1-RSS-4GIB-20261116`.

## Authority and scope

The user authorizes a new r17/root release with B1 owned (including the live foreground parent) and inner-group sampled RSS limited to **4 GiB = 4294967296 bytes**. Comparison remains `<=` for acceptance in both domains. One new unique FULL1 may rerun all 278 sealed commands with every other gate unchanged. This amendment does not authorize the implementer to launch the prefix, FULL1, or FULL2, create a carrier or launchd job, start production PG, write Git, switch branches, or touch main/B2.

The only production source edit is `v25/harness/m1_b1_process.py:18`, from `3 * GIB` to `4 * GIB`. `docs/designs/v25-rust-control-pump-2026-11-06.md` remains byte-frozen because it belongs to source750 and to the F07 1792-byte exact-inverse exception. This document is the forward 4 GiB amendment; it does not rewrite the design, the 3 GiB amendment, historical package bytes, or the historical meaning of any 2 GiB/3 GiB acceptance or failure. In particular, r16's observed `3291889664 > 3221225472` remains a 3 GiB failure even though that value is accepted by the new 4 GiB boundary.

Any older text that describes 3 GiB as the current value, including `v25/README.md` and the FFD release contract, is historical for r17 and is superseded only within this amendment's explicitly authorized scope. Those files are not edited by this work item.

## Unchanged resource and business gates

- owned domain includes B1-owned processes and the live foreground parent; inner domain remains the command group/batch tree.
- Guardian accepts `rss <= 4294967296` and rejects above it with `b1_guardian_rss_resource`.
- inner owner rejects `group_rss_bytes > 4294967296` with `b1_resource_group_rss`, hence equality is accepted.
- Sampling remains a sampled-RSS control, not a hard allocation limit or a guarantee between samples. Worker and native maxrss remain separate observations.
- Start reserve-adjusted free space remains 13958643712 B; run free 8589934592 B; scratch maximum 6442450944 B and abort 5905580032 B; command 240 s; Guardian 14400 s; external owner 14430 s; output 33554432 B; nominal sample period 0.5 s.
- All original business, proof, PG/network/transaction, cleanup, supplemental, independent-audit, and root-acceptance predicates remain unchanged. Non-B1 `2147483648` fields are not rewritten.

## Opportunity and prefix decision

The failed r16 `C01-FULL1-REPLACEMENT-01` remains consumed. The new FULL1 opportunity is named `C01-FULL1-REPLACEMENT-02`; it is unique and is not consumed by static controls, `instantiate()`, or offline preflight rehearsals. FULL2 retains its original unused opportunity and is not prepared or launched by this work item.

Because the candidate source changes after the accepted 3 GiB prefix, the original plan's invalidation rule requires a new fresh278 prefix before FULL1. The FFD contract's reuse clause applies only to the unchanged old candidate and cannot be reused silently. The r17 forward release-contract rebind must name a new prefix lane, its independent acceptance, and its root acceptance. FULL1 cannot start until those acceptances exist. The prefix is a separate qualification and is not a second FULL1.

## Required evidence, not acceptance

The implementer must recompute actual source750/closure46, prove exactly one source-row change, rebuild the seven-domain qualification/rebind, run the bounded original named-function R4 predicate, exercise real production boundary code without allocating 4 GiB, close all 23 writer calls under C01–C18, and build a clean r17 static/forward package with fresh prefix/full1/full2 lanes. All four r16 runtime patches must be folded into reviewed r17 bytes; a defect requires a new revision, not a runtime hot-patch.

Independent reviewers and root must still accept the source/qualification delta, forward capacity, final static package, and release-contract rebind. The implementer does not self-grant those acceptances. Actual prefix/FULL evidence remains absent and B1 remains UNVERIFIED; M1 remains INCOMPLETE; `production_authorized=false`, `b1_acceptance=false`, and `m1_complete=false` throughout this handoff.

## Stop conditions

Stop and report instead of improvising if: more than one source byte delta appears; source counts differ from 750/46; the 23-writer count or topology differs; a writer lacks a fixed cap/schema or cannot be covered; a new capacity measurement would be needed; the release contract cannot be rebound to the fresh prefix; free space is insufficient; a control fails after final seal; or any production launch would be required to finish the static work.
