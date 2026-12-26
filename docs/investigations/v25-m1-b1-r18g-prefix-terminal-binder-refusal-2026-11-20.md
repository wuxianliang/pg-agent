# Investigation: r18g prefix terminal binder refusal

Date: 2026-11-20

## Summary

The detached r18g PREFIX_ONLY run reached its expected diagnostic terminal, but the original independent reader rejected the terminal evidence before the postterminal binder could assemble a schema bundle. The refusal is a real acceptance blocker; no resource audit or FULL1 launch is authorized from this run.

## Runtime terminal evidence

- run: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18g-e11-rss4-prefix-release-01/lanes/prefix/run-01`
- owner completion: `owner/completion.json`, SHA256 `964a45aed26288514f8e497ae1676247a03de19d818a606b71042ac574086927`
- outer/owner classification: exit 2, `b1_a2_memory_prefix_stop`, business_pass=false
- nested terminal: expected 278; all registered groups gone; cleanup errors empty; PG owner `RETURNED_UNUSED`
- launcher failure: diagnostic reason `b1_a2_memory_prefix_stop`
- source: 753 files, aggregate `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`

These facts are compatible with the diagnostic prefix stop, but they do not establish B1 acceptance.

## Postterminal dispatch

A fresh dispatch was created with binder V1 and resource auditor V2 pins, root audit authorization true, runtime immutability true, and acceptance flags false. Dispatch SHA256: `7c0250c841e2f77175d94840301b0f7b410d1963430deabd32490aedbb8b16fd`.

The binder was invoked with the pinned package and ROOT-RELEASE digests. It returned exit 2 with:

```json
{"status": "REFUSED_NOT_ACCEPTANCE", "error_class": "ReaderError", "reason": "json_canonical:owner/completion.json", "acceptance": false}
```

Binder stderr SHA256: `a6fb99c7ceaded6a9d697575701ad7dfe25c828c68eecde2d62638e6d61c5113`. No binding output or resource-audit output was created. Resource auditor V2 was therefore not run.

## Root cause / disposition

The pinned prefix reader requires every JSON file it reads to equal canonical JSON bytes plus a final newline. Its `json()` path enforces this at `prefix-reader-r18g.py` around lines 228–233. The actual `owner/completion.json` is valid pretty-printed JSON, but its bytes are not canonical, so the original reader rejects it. Reformatting or replacing this historical RUN file would mutate evidence and is forbidden. The diagnostic exit 2 must remain a failed/unverified predecessor until a fresh qualified lane produces reader-accepted terminal evidence.

## Current state

- B1: UNVERIFIED.
- M1: INCOMPLETE.
- FULL1: not started; no final FULL target, reserve adoption, signing, PREPARE, or launch.
- Draft reserve/accounting files remain candidates only and retain accepted/root/production/B1/M1 false flags.
- Source and `m1_b1_regression.py` remain byte-frozen.

## Next restart action

Preserve this run and all refusal artifacts. Do not run resource audit against the refused binder bundle, do not alter RUN evidence, and do not lower canonical/cleanup/resource predicates. A new qualified prefix lane or an explicitly reviewed producer fix is required before predecessor acceptance and FULL1 scheduling.