# v25 M1 B1 — r17g prefix closure-argv rebind coordination

Date: 2026-11-17
Revision: `r17g-prefix-closure-rebind-01`
Status: UNSIGNED STATIC CANDIDATE — no root allocation, no PREPARE, no launch.

## Observed failure

The r17f prefix lane was consumed by one prefix execution on 2026-11-17. The outer
aborted in 0.22 s with `Unverified: b1_full_closure_schema`, before creating
`run-01/guardian`; `commands_started=0`. The launch argv worker tail pinned
`PROPOSED-PYTHON-CLOSURE.json` (25,793 B, v1, 135 files) while `closure_read` requires
v2 and `expected_worker_argv` pinned `PYTHON-CLOSURE-R17.json` (21,916 B, v2, 112
files). No PG, provider, carrier, or launchd was started.

## Rebind

The launch argv worker closure triple is replaced with the v2 r17 closure; every
old-lane path is relocated to the fresh r17g lane. Source, qualification, capacity,
R4 and control receipts are unchanged. Root release flags are false in this
candidate; the replacement opportunity `C01-PREFIX-R17G-REPLACEMENT-01` and the
single PREPARE remain explicit root acts. No hot patch, no retry of the consumed
lane.

## Root allocation and signature (2026-11-17)

Root explicitly allocated `C01-PREFIX-R17G-REPLACEMENT-01` after the independent
review returned ACCEPTED with `blocking: []`. The r17f original prefix opportunity
is consumed; this is a replacement, not a retry. The four active release/control
flags are signed true, and one r17g PREPARE is authorized. The replacement prefix
execution is NOT pre-authorized and remains a separate root confirmation.

Review: `a913db38d66f2b4a3bf7331cd24fbcb9770ee474596c1eaffe5b9e9babf4bdc4`
Allocation: `a264817f98ed3df7c34312e55ce9afd84a42db129663cf91b641dc8fec60d544`
