# r17h source-refresh independent review — addendum 01

Generated: 2026-11-17T07:49:29Z

**Amended verdict: PASS (static substrate). `blocking: []`. `root_acceptance: false`; lane acceptance: none; `production_authorized: false`.**

The 09:09 review (`e63169cb…`, 19,618 B) remains valid for the r17h **static substrate**: source identity, qualification, R4 rebind, frozen control, and both FULL-lane release sets are byte-identical to what it certified. The **prefix release shell** changed more than the checklist states — **all eight** release files were rewritten, not three — and every changed byte is accounted for by the 01:12:41Z root signature and the 01:14:07Z reserve repair. Each of the eight was reconstructed byte-exactly to its reviewed pin, so no unexplained byte remains.

This PASS does not reinstate an unsigned candidate, does not accept the signed lane, and does not assert that execution is locked. See §6 and §7.

## 1. Checklist premise vs the byte record

| Checklist claim | Recomputed from raw bytes |
|---|---|
| three prefix files changed | **eight of eight** changed |
| `RESERVE-ADMISSION` 2,056 / `0d5a7fb1…`, `stage=prelaunch` | exact; mode 0600; mtime 01:14:07Z |
| `UPSTREAM-INPUTS` 3,572 / `2167ff4f…` | exact; mode 0600 |
| `LANE-RELEASE-FIELD-CONTRACT` 2,134 / `b86d89cf…` | exact; mode 0600 |
| diff limited to reserve stage + release-flag binding | true, once the 01:12 signature is included |
| source / qualification / R4 / control unchanged | true (§5) |
| `EVIDENCE-INDEX` still pins pre-repair | true; documented deviation, not rewritten (§6) |

The five files the checklist omits — `LITERAL-SPEC.json`, `ROOT-CANDIDATE-RELEASE.json`, `ROOT-OWNED-VALIDATION.py`, `ROOT-OWNER-LAUNCH.json`, `PACKAGE-MANIFEST.json` — were rewritten at 01:12:41Z by `SIGN-R17H.py`. They are release-binding, not source, changes.

## 2. Prefix release set: review pin to current

| File | Review pin (09:09) | Current | Changed bytes |
|---|---:|---:|---|
| `RESERVE-ADMISSION.json` | 2,085 / `0c8f4951…` | 2,056 / `0d5a7fb1…` | stage only (prelaunch_pending_independent_and_root -> prelaunch) |
| `UPSTREAM-INPUTS.json` | 3,576 / `ced4ee13…` | 3,572 / `2167ff4f…` | sign: 4 release booleans, root_candidate_release, root_lane_release 2,138/ee0a5981 -> 2,134/b86d89cf, package_manifest 8fbf860a -> 21dc529e, updated_coordination_log r17g 1,711/209204af -> r17h 1,596/eb18a76a; repair: reserve_admission 2,085 -> 2,056 |
| `LANE-RELEASE-FIELD-CONTRACT.json` | 2,138 / `ee0a5981…` | 2,134 / `b86d89cf…` | sign: 4 release booleans false->true, root_candidate_release pin 1,996/f1758c2c -> 1,992/bd2ba34f; repair: reserve_admission pin 2,085/0c8f4951 -> 2,056/0d5a7fb1 |
| `LITERAL-SPEC.json` | 125,509 / `a4f8be8a…` | 125,910 / `a25be976…` | status, execution_state, r17h binding (opportunity_allocated, root_release_issued, allocation added) |
| `ROOT-CANDIDATE-RELEASE.json` | 1,996 / `f1758c2c…` | 1,992 / `bd2ba34f…` | 4 release flags false->true |
| `ROOT-OWNED-VALIDATION.py` | 15,841 / `098d094a…` | 15,841 / `f59f558a…` | inline LITERAL-SPEC size/sha256 literal |
| `ROOT-OWNER-LAUNCH.json` | 1,202 / `fba82afd…` | 1,202 / `df898d1a…` | root_owned_validation pin |
| `PACKAGE-MANIFEST.json` | 6,854 / `8fbf860a…` | 6,854 / `21dc529e…` | 3 rows (LITERAL-SPEC, ROOT-OWNED-VALIDATION.py, ROOT-OWNER-LAUNCH) |

Size arithmetic corroborates the field lists: 2,138−4 = 2,134 and 3,576−4 = 3,572 are exactly four `false`→`true` flips, and every pin swap is length-neutral.

## 3. Reconstruction of every intermediate

Pre-sign and pre-repair bytes are not retained as files. I inverted the mutation lists in `SIGN-R17H.py` and `REPAIR-R17H-RESERVE-STAGE.py` against the current canonical JSON and checked SHA-256 at each stage. Canonical form is `json.dumps(sort_keys=True, separators=(',',':')) + "\n"`; every current file round-trips byte-identically, so the inversions are exact.

| Version | Size | SHA-256 | Expected by |
|---|---:|---|---|
| reserve pre-repair | 2,085 | `0c8f4951…` | review / allocation-03 |
| contract post-sign | 2,134 | `316b6539…` | repair `before` |
| contract pre-sign | 2,138 | `ee0a5981…` | review / allocation-03 |
| upstream post-sign (lane) | 3,572 | `9906fa5a…` | repair `before` |
| upstream post-repair (signed) | 3,574 | `f826a736…` | repair `after` |
| upstream pre-sign | 3,576 | `ced4ee13…` | review / allocation-03 |
| literal-spec pre-sign | 125,509 | `a4f8be8a…` | review |
| candidate-release pre-sign | 1,996 | `f1758c2c…` | review |
| validation pre-sign | 15,841 | `098d094a…` | review |
| launch pre-sign | 1,202 | `fba82afd…` | review |
| manifest pre-sign | 6,854 | `8fbf860a…` | review |

All eleven reconstruct exactly. The upstream chain is complete in both directions: `ced4ee13` → `9906fa5a` → `f826a736` → `2167ff4f`.

## 4. `signed/prefix/` mirror

Eight files, eight equal pairs, all mode 0600:

| File | Size | SHA-256 (lane = signed) |
|---|---:|---|
| `LANE-RELEASE-FIELD-CONTRACT.json` | 2,134 | `b86d89cf1b243ec82b2ea920772fb5be443982e944c54481d0c319f6770f8935` |
| `LITERAL-SPEC.json` | 125,910 | `a25be9766158f35b4184fa406eda0857c58eed9bfb2ed0832d7842f3df7189aa` |
| `PACKAGE-MANIFEST.json` | 6,854 | `21dc529ef6ba583612189a33602583c3862305bb464f779978fc197f970a1e18` |
| `RESERVE-ADMISSION.json` | 2,056 | `0d5a7fb124b9b668dc6f8ce72f1e9f12eefe1039dc153da1cbcc53a357f436b6` |
| `ROOT-CANDIDATE-RELEASE.json` | 1,992 | `bd2ba34f5af9cda1937ee2b4b01871fdc337ea7f145d5fdd230815ff086862a2` |
| `ROOT-OWNED-VALIDATION.py` | 15,841 | `f59f558ae0dd1c48d3c2b13c492dc47f92da5bfc9d62871b2b502795c86879c4` |
| `ROOT-OWNER-LAUNCH.json` | 1,202 | `df898d1a36acbe8c9170dbc3a7ee5e16450183a9532d96019b8547cb94e52a32` |
| `UPSTREAM-INPUTS.json` | 3,572 | `2167ff4f06ad74409385d45619de2f2e1c14fb4f5cc37a583631e62aeaf51dc2` |

`MIRROR-R17H-SIGNED.json` (6,279 / `c79b7634…`, recorded 01:15:12Z) records `byte_identical` true for all eight and status `R17H_SIGNED_RECORD_MIRRORS_LANE`.

Because every signed file is byte-identical to its lane file, the mirror adds no reference of any kind, live-lane or otherwise. The 40 `r17g`/`r17-wi3` `run-01` path strings in `LITERAL-SPEC.json` are inherited from the reviewed file (its inverted hash is `a4f8be8a…`); the mirror neither adds nor resolves them. The lane's 208 pin objects (128 distinct paths) were walked: every target exists and matches size/SHA/mode except the mutable coordination log in §7.

## 5. Unchanged substrate

- **Source.** All 750 `CANDIDATE-SOURCE.json` rows rehashed from raw bytes (246,734,532 B): 0 mismatches. Aggregate recomputed as `sha256(canonical(rows))` = `1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9`. `CANDIDATE-SOURCE.json` is 95,888 / `8c963492…`. The 111,715,893 B numeric vector is one of the rows and therefore included. No source file has an mtime later than the review.
- **Qualification.** All eleven reviewed pins match: `FORMAL-B1INPUTS-CAPTURE-R17H` 193,716 / `d103fdd7…`; `FORMAL-EXTERNAL-IDENTITY-R17H` 1,093,609 / `37058400…`; `PYTHON-CLOSURE-R17` 21,916 / `6b6ffa82…`; `QUALIFICATION-RESULT-R17H` 3,206 / `7bf167b6…`; `QUALIFICATION-REBIND-R17H` 3,574 / `5e9f08e6…`; `R4-INPUTS-R17H` 3,080 / `168b9b44…`; `r4-rebind.py` 6,359 / `c7e9368e…`; `R4-REBIND-RECEIPT` 1,746 / `14f948be…`; `RESERVE-DELTA-CHECK` 9,520 / `22cf535d…`; `EXTERNAL-R17-DECLARATION` (r17-wi3) 4,670,303 / `19098b9b…`; frozen control handoff 7,181 / `73391da8…`. Qualification mtimes are all 00:47Z.
- **FULL lanes.** full1 and full2 each match the review's seven-file table 7/7, modes 0600; manifests `299ba02f…` and `a1d7bfcd…`. full1 still carries `root_final_candidate_release=false`, `root_run_release=false`, `production_authorized=false`. They were not touched and are not fixed here.

## 6. Evidence index and scope transitions

`EVIDENCE-INDEX.json` is 18,262 / `b2aab4de…`, unchanged since 00:47Z; its self-hash equals `VERIFY-R17H-RECEIPT.evidence_index`, so it is the verified historical index. Its 52 rows pin all eight prefix files at the **review-time** hashes (`0c8f4951`, `ced4ee13`, `ee0a5981`, `a4f8be8a`, `f1758c2c`, `098d094a`, `fba82afd`, `8fbf860a`) and contain no `signed/`, `run-01/` or `preflight-01/` entry. It is a stale-static-index deviation and **must not be rewritten**; the signed and admission receipts are the post-repair record.

Scope transitions after 09:09 (recorded, not reviewed here):

- 01:12:41Z root signature (`SIGN-R17H-RESULT.json`, 3,706 / `d2e9cbc6…`): five lane files rewritten, signed mirror created.
- 01:14:07Z reserve repair (`REPAIR-R17H-RESERVE-STAGE.json`, 9,244 / `8b8ed80e…`): `stage` set to `prelaunch`, two join pins rewritten.
- 01:14:44Z signed verification (`VERIFY-SIGNED-R17H-RECEIPT.json`, 3,419 / `b824d820…`), 01:14:49Z admission-02 (6,636 / `ae418e90…`), 01:15:12Z mirror normalisation.
- 01:53:05Z PREPARE: `preflight-01/` (13 entries) and `ROOT-RELEASE.json` (2,908 / `3504fadb…`) now exist.
- 02:17:15–03:29:49Z prefix run: `run-01/` holds 32,603 entries. `PREFIX-R17H-RESULT.json` (98,832 / `bb6f655e…`) records `status=PREFIX_FAILED`, exit 2, 4,353.846 s, `timed_out=false`, `retry_authorized=false`, single attempt consumed. The run is outside this static addendum and is not accepted here.

The review's statements that the lane is unsigned, that execution is locked, and that no `run-01`/`preflight-01` exists no longer describe the live lane. They describe the 09:09 snapshot only.

## 7. Deviations (non-blocking for the static verdict)

1. **`EVIDENCE-INDEX.json` pre-repair pins.** Confirmed and deliberately left unchanged.
2. **Coordination-log pin is stale.** `UPSTREAM-INPUTS.json` pins `docs/reviews/v25-m1-b1-r17h-coordination-2026-11-17.md` at 1,596 / `eb18a76a…` (the 01:12 value). The live file is 5,467 / `6501790b…`, appended after the run. `PREPARE.py:67` (`verify(upstream['updated_coordination_log'])`) and `ROOT-OWNED-VALIDATION.py:33–34` (`checked_pin`) both validate this pin, so **a re-run of PREPARE or ROOT-OWNED-VALIDATION would fail here**. This does not invalidate the static byte review — the log is not a build input — but any future revalidation needs a signed re-binding, not a rewritten static index. Not fixed by A1.
3. **Checklist premise undercounts the change.** Three files were named; eight changed. All eight are accounted for above.

## 8. Git and mutation boundary

HEAD is `324ca7396b7f72ce5de8555766162bed618a630f`, unchanged. The pre-build index pin is 206,036 / `77a97595…`; the current index is 206,740 / `d0b14703…` (mode 0644). Read-only `git status`/`git diff --cached` can refresh the index stat cache; this is the same post-run observation already recorded in addendum-01 §4. No ref, tree, HEAD, or staged content was written; `git diff --cached` is empty.

## Findings

| Severity | Path | Disposition |
|---|---|---|
| Blocking: none | all reviewed paths | No wrong pin, source row, aggregate, R4/control binding, or unexplained structural change. |
| Informational | checklist §A1 | Says three files changed; eight did. The conclusion is unaffected; the file set is corrected here. |
| Informational | `lanes/prefix/UPSTREAM-INPUTS.json` | Mutable coordination-log pin is stale after post-run appends; would block a PREPARE re-run. |
| Informational | `EVIDENCE-INDEX.json` | Pins the pre-repair stage by design. Do not rewrite. |
| Scope | `lanes/prefix/run-01`, `preflight-01`, `ROOT-RELEASE.json` | Post-review execution artifacts; outside this static addendum. |

## Amended recommendation

**PASS on the static substrate; no r17i is required for the static verdict.** Root may treat the 09:09 source/qualification/R4/control/FULL findings as intact and the prefix release rewrite as the documented sign-plus-repair transition.

A2 must not restate "unsigned" or "execution locked", and must not treat the signed lane or the prefix run as accepted by this addendum. The prefix run ended `PREFIX_FAILED` and consumed its single attempt; no retry exists. If root wants a *revalidatable* current lane rather than a static-substrate verdict, that is a separate signed re-binding act covering the coordination-log pin.

`root_acceptance: false`. No lane, prefix, FULL1/FULL2, B1 or production acceptance is claimed. No retry, PREPARE, execution, provider, PG, carrier, launchd or Git write was performed.
