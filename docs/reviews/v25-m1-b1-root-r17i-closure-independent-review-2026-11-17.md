# r17i FULL1 closure/package independent review — 2026-11-17

**Verdict: PASS.** The sealed r17i full1 package is internally consistent and ready for root
acceptance plus one PREPARE. No blocking defect. This review does not grant root acceptance,
production authorization, or PREPARE authorization; it did not invoke PREPARE and did not launch.

Package: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17i-full1-release-01/`
Seal: 8,275 B / `b80cec18e164c8c0907120c927211928e29856553b212376237912529f96e03d` (25 files,
self-excluded, `prepare_executed=false`, `production_authorized=false`, `r17h_mutated=false`).

## Checks

| # | Check | Result |
|---|---|---|
| 1 | Seal / extras / modes | **PASS.** 25/25 size+SHA-256+mode pins verify; no file outside the seal except `SEAL-R17I.json`; all files 0600, all package dirs 0700 (including empty `owner-home/{cache,config,data}`). |
| 2 | Module diff | **PASS.** OLD `031ed680…`/6,565 → NEW `5fe6d8c0…`/6,565. Only `AGGREGATE` changed, line 11, 59/64 byte positions differ (five hex digits coincide). AST: `AGGREGATE` is Store at line 11 and Load only as `source_aggregate=AGGREGATE` in `document()` line 70; no arithmetic or branch. `PRIVATE-IO.py` is byte-identical to r17d (3,497 B / `eedbf452…`). |
| 3 | Consumer diff | **PASS.** r17d `62be8d55…`/11,534 → r17i `d529e055…`/11,884; exactly `FORWARD_SHA` and `ACCEPTANCE` changed. `HERE` is the r17i revision root, so `R14`, `LIVE`, and `HERE.parents[4]` resolve (consumer executed read-only). `load_acceptance` reads `markdown` bytes, requires `accepted is True`, `source_aggregate == 1a68e6a0…`, both `full1`/`full2` lanes, and `forward_module == 5fe6d8c0…`/6,565. No `c3323969`/`031ed680`/`f419fdb5`/`23eab867` as current pins. |
| 4 | PREPARE diff | **PASS.** r17h `47ab94ba…`/19,049 → r17i `1ae2176b…`/19,422; exactly four literal sites: consumer path, `_acceptance` (markdown + new `forward_module`), `_forward_module`, `static_recipe`. No r17d consumer/recipe/module path. `_acceptance` equals both the consumer's `ACCEPTANCE` and the recipe's `acceptance`. Active fields contain no PENDING. The r17h `PG_owner`/history block remains at lines 59–63/168, asserted explanatory-only/receipt-false; it is not active PENDING. |
| 5 | Production reserve | **PASS.** `assert_production_reserve(RA,'full1',consumer['ACCEPTANCE'])` passed, returning `B_fwd=2,300,724,597`, `A_fwd=2,307,661,824`, `D_fwd=2,309,402,624`, `C_fwd=2,309,402,624`, `R_candidate=2,478,190,592`. `assert_lane_templates` passed on both live r17-wi3 lanes; `carrier_capture_argv` passed with r14 `CAPTURE-FOREGROUND-NATIVE.py` (2,716 B / `acccd2b9…`). `VERIFY-R17I.py` was not run because it creates `VERIFY-R17I-RECEIPT.json` outside the two allowed outputs; its checks were independently recomputed. |
| 6 | Release joins | **PASS with one traceability limitation.** RA `accepted=true`, `stage=prelaunch`, `root_package_acceptance=true`, `static_recipe`/`acceptance`/`forward_module` all resolve; R=2,478,190,592, metadata=2,309,402,624, payload=168,787,968. LRFC/UPSTREAM R4+control+root-final+root-run flags true; PREDECESSOR accepted/independent/root-acceptance PASS; RCR root/independent/final/source-finalization true. `package_manifest_sha256` = actual manifest `f1fdb523…`/8,747 B. Manifest has 26 rows: 6 r17i revision-root closure rows, 6 r17i lane rows, 14 r5 static rows; all 26 pins verify; `root_admitted=false`. Instantiate argv length 28, tail = lane dir / template `eabf28f4…` / upstream `7fcf3405…`; `actual_argv == argv`. Template caller argv tail = `3efde61f…`, `--root-upstream-sha256`, `RUNTIME_UPSTREAM_SHA256_REQUIRED`. Owner-home env points at the empty 0700 dirs, no PG*/provider keys. No `carrier-01`/`I12-CALLER.lock` in the package lane or live full1/full2. |
| 7 | Adjudication | **PASS** as a package; the free-space question is a separate launch gate (below). |

## G2/G3/G4

- **G2 — PASS with limitation.** `R4_named_function_rebind_independently_accepted` and
  `current_controls_independently_accepted` are true in LRFC/UPSTREAM. `e63169cb…` (r17h independent
  review, 19,618 B) is named in `FORWARD-CAPACITY-ACCEPTANCE-R17I.json` (`aggregate_provenance.review`)
  and `ROOT-ADOPTION-R17I.json` (`r17h_source_review`) and re-hashes. `7ce987b4…` (r17h root static
  acceptance, 32,138 B) re-hashes from disk, but is **not cited anywhere inside the sealed package**;
  it is named only by the external `ROOT-R17I-BUILD-02` order. This is a traceability limitation, not
  a false flag or byte inconsistency.
- **G3 — PASS.** `6ff76df6…` (12,669 B), `f6f176d9…` (56,245 B), and coordination log
  `fd772cca…` (163,596 B) all re-hash from disk and appear in the expected pins.
- **G4 — PASS.** No old `r17h-source-refresh-01/lanes/full1` path, `2fa20a53`, `5aa8a601`,
  `23eab867`, or `r11-wi3-final-01/lanes/full1` in the five carrier/PREPARE/consumer/template/
  instantiate files. `r17-wi3-rss4gib-01` appears only as the consumer's intentional `LIVE` root and
  as STATIC-READ-PINS indices 0/16/46/47. Historical pins classified unchanged: STATIC-READ-PINS
  44/45 (r17d recipes), acceptance `previous_r17_review` `c3323969…` (`proposal_only_not_acceptance`),
  r17d capacity/writer-inventory/C5-equivalence, and r11/r14 capture pins.

## Launch-free gate (separate, not a package defect)

Recorded reading 15,893,852,160 B; independent `statvfs` now 15,808,286,720 B. R = 2,478,190,592 B.
Free−R is 13,415,661,568 B at the recorded reading and 13,330,096,128 B now, below the
13,958,643,712 B floor. The start-free condition `free >= 13,958,643,712` still holds at both
readings, but the markdown's `13,958,643,712 + R` launch precondition is not met. Re-check free
space at launch; do not treat this as a package byte/join defect.

## Findings / defects / limitations

- **Blocking defects:** none.
- **Findings:** all seal, diff, pin, join, mode, and flag values above are recomputed from bytes and
  agree with the package's own receipts.
- **Limitations:** (1) `7ce987b4…` is not cited inside the sealed package; (2) the launch-free
  precondition is currently below floor+R; (3) future `run-01/owner|guardian` paths in LITERAL-SPEC
  and INDEPENDENT-ACCEPTANCE-INPUTS are absent by design; (4) VERIFY-R17I.py was not executed because
  it writes a receipt outside the allowed outputs.

## Verdict

**PASS** — package sound, `blocking: []`, `root_acceptance=false`, `production_authorized=false`,
`prepare_authorized=false`.
