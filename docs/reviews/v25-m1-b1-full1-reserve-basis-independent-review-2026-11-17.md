**PASS**
blocking: []

# v25 M1/B1 full1 reserve-basis independent review (r17i)

Date: 2026-11-17
Scope: bounded independent review of the r17i FORWARD-CAPACITY refresh against the r17d module, the r17h source aggregate, the 23-row writer inventory, the R arithmetic, the method limits, and the acceptance-recipe adjudication. Read-only; no PREPARE, PG, lane, or r17h/r17d execution was run. This is **not** root acceptance, lane/package acceptance, B1 acceptance, production authorization, or M1 completion.

## Inputs actually read (size / SHA-256)

| Input | Size | SHA-256 |
|---|---:|---|
| OLD `r17d-release-01/FORWARD-CAPACITY.py` | 6,565 | `031ed680fd180425e19b2b75821e3e645c99020735046bfebac5df660a3c9bab` |
| NEW `r17i-full1-release-01/FORWARD-CAPACITY.py` | 6,565 | `5fe6d8c0049588b88f2072bfc1b5a1415372d63a52c7b402d98ed65a9ab6768c` |
| Proposal `FORWARD-CAPACITY-ACCEPTANCE-R17-REVIEW.json` | 5,535 | `c3323969bc526cd2dc435e74c4e7a4638ba117830d6bf0a4e5867e029b5b589c` |
| Old root method acceptance (2026-11-15) | 3,213 | `d1c7d6e7cc8e0a8d0bf6e1fe30b50fea10c54cc585fdbab8bcfaacd4fa40ed64` |
| C5 `C5-CAPACITY-EQUIVALENCE.json` | 763 | `d973f655b90b8f0b9774300d5951ef35d7358f88e5f3f40e7c75f85239c4a0ce` |
| `WRITE-SITE-INVENTORY.json` | 25,606 | `964ea60b6fa23dff7847ac0150c69e508ac9b05c7a4ee17750403878c9f7d963` |
| `FORWARD-CAPACITY-R17.json` | 7,178 | `613c5ff816319a50af30c36fef530e409d682a6f63ba4e28d124ebdaff53220c` |
| r17h independent review | 19,618 | `e63169cb3b928bf60ed117998e5cbaf3fdabd7e87ee866d6adfe9df3ef4fed53` |
| r17h static root acceptance | 32,138 | `7ce987b413b0e11d451e502f223973f0500176cdc06fde48cc77740fd55b0a5a` |
| r17h capacity unblock | 5,446 | `27bc9008a5606dcadde11f244a2042d2731796dbf0a071b8f88c097019029d5b` |
| `MODULE-DIFF-R17I.json` | 975 | `93491f9336009f14faade90cc755c3835690306e4afbce43759b9273085a20a4` |
| r17i `PRIVATE-IO.py` | 3,497 | `eedbf452edbc12a973d4bd83bf23cc7a5e49df1df64bd822fee793aa3a674e26` |

## 1. Byte diff: only the AGGREGATE provenance literal changed

`cmp -l` and `diff -u` show exactly one changed line: the 64-byte AGGREGATE literal region at bytes 322-385 (inclusive). Size is unchanged at 6,565 B. 59 byte positions differ inside that region; the other five characters are coincidentally identical hex digits. No other byte differs. The new SHA-256 is `5fe6d8c0...`; the old is `031ed680...`.

`AGGREGATE` occurs only twice in the module: line 11 (definition) and line 70 (`source_aggregate=AGGREGATE` in `document()`). It is not used in `lane_forward()`, in `PAYLOAD`/`CLAIM_*`/`AUDIT_*` arithmetic, in `require`, or in any branch. R is computed solely from `RAW`, the fixed charges, and `PAYLOAD`; `document()` additionally checks `fwd == MANDATED` and the raw C=max identity. Therefore OLD and NEW are **functionally equivalent for the R computation**. The OLD `23eab867...` label was stale for the r17h source and wrong as provenance, but it never affected R or any assertion. It is a non-functional label defect, not a blocking R defect. The new module corrects the label to `1a68e6a0...`.

The companion `MODULE-DIFF-R17I.json` says `bytes_changed: 64`; that is the replaced literal width, not the count of differing byte positions (59). The substantive claim — only AGGREGATE changed, no logic/numbers — is correct; the count wording is a minor imprecision.

## 2. Inventory: 23 rows unchanged, vector absent, old aggregate label remains

The inventory has exactly 23 `writer_calls` and `writer_call_count=23`. Recomputing its own rows: all 23 have `delta_R=0`, `AST_call_exact=true`, `default_zero=false`, and every `charge.delta_A/B/D` is zero. I independently re-hashed all 23 `writer_pin` targets: all 23 size/SHA-256 pins verify (0 mismatches). Spot checks against the pinned target bytes also match the recorded `final_line`/`call`:

- W01 `CARRIER-ATTEMPTS.py:43` — `PENDING.json` write; pin `f0c715bf...` / 5,590 B.
- W05 `CARRIER-REFUSAL.py:34` — `REFUSAL-ACCEPTED.json` write; pin `40fa9639...` / 4,213 B.
- W11 `PRODUCTION-OBSERVER.py:36` — phase `.claim` write; pin `98fcc799...` / 5,860 B.
- W21 `NORMAL-DELIVERY.py:62` — `NORMAL-DELIVERY.json` write; pin `516b86a0...` / 9,868 B.
- W23 `GENERATE-STATIC.py:14` — static output helper; pin `fd9505ce...` / 19,842 B.

`pg_numeric` and `vectors` do not occur anywhere in the inventory bytes. The numeric vector path is absent. The r17h independent review, section 4, independently reports the same result for the r17h candidate: all 23 write-site pins verify, all 23 report `call_exact=true` and `delta_R=0`, and the numeric vector path is absent.

Limitation (non-blocking, must be labelled): this inventory is the r17d artifact and its top-level `source_aggregate` remains `23eab867...`; its `writer_pin` paths are r11/r14 evidence copies, not live `v25/` sources. It is therefore **not itself a 1a68e6a0-era recomputation**. The 23 rows are unchanged because the r17h delta touched only the numeric vector, which no row references, and the r17h review verified the carry-forward. A new acceptance may pin this inventory only as the r17d baseline plus the r17h review, never as proof that the inventory was re-rendered at `1a68e6a0`.

## 3. Arithmetic: R values, gate, free-space precondition

Recomputed from the module constants:

- full1: B_fwd `2,300,724,597` = 2,300,593,429 + 96 + 131,072; A_fwd `2,307,661,824`; D_fwd/C_fwd `2,309,402,624`; R = 2,309,402,624 + 168,787,968 = **2,478,190,592**.
- full2: B_fwd `2,300,724,597`; A_fwd `2,309,300,224`; D_fwd/C_fwd `2,310,418,432`; R = **2,479,206,400**.
- Start gate: 13,958,643,712 + 2,478,190,592 = **16,436,834,304**. The 16,734,306,304 free figure is 297,472,000 above that gate.
- full2, if recorded: 13,958,643,712 + 2,479,206,400 = 16,437,850,112, i.e. 296,456,192 below the same free snapshot. Full2 remains unauthorized and must re-measure.

C5 independently gives R full1 2,478,190,592, full2 2,479,206,400, prefix 183,300,096, with `delta_R=0`, `added=0`, `removed=0`, `source_files=750`, `writer_calls=23`, `new_measurement=false`. The r17h review section 4 gives live vs candidate R unchanged for all three lanes with `delta_R=0` (full1 2,478,190,592; full2 2,479,206,400; prefix 183,300,096). Thus delta_R=0 holds for both FULL lanes across the r17d and r17h deltas.

The 16,734,306,304 number is a **host free-space snapshot used as a launch precondition**, not a capacity measurement. The r17h capacity-unblock note says "host capacity only", does not authorize PREPARE, and states PREPARE re-measures `free` at start. The method remains `FORWARD_BUDGET_SYNTHESIS_NOT_MEASURED`.

## 4. Method limits preserved

- `claim_allocated_16384`, `audit_logical_131072`, and `audit_allocated_262144` each carry `mathematical_bound=false`; `claim_logical_96` carries no bound claim (it is an exact 48*2 logical charge).
- `D_fwd_is_measurement=false` in both module lanes and in the reserve/recipe artifacts.
- `empirical_measurement_performed=false` in the r17h full1 `RESERVE-ADMISSION.json` and the rendered recipe.
- `sufficient_bound` is null/absent; no `sufficient_bound=true` occurs.
- No `mathematical_bound=true` occurs; the r17d rendered recipe has `mathematical_bound=null` and the components have false.
- `measurement_rerun=false` and `r11_bytes_unchanged=true` remain in the module; no new measurement is claimed.

The 16,734,306,304 free observation does not create an empirical capacity measurement and must not be upgraded to a sufficient bound.

## 5. Adjudication: may a new r17i acceptance set the three booleans?

**Yes, but only for the forward-capacity method/R acceptance (the `FORWARD-CAPACITY-ACCEPTANCE-R17I.json` artifact), and only under the following exact conditions. It must not be represented as r17i lane/package acceptance, root package acceptance, B1 acceptance, production authorization, or M1 completion.**

1. **New artifact, new consumer pin.** The new acceptance is a new r17i record. The new consumer/recipe must pin its path, size and SHA-256, and must pin the NEW module `5fe6d8c0...` / 6,565 B. The old module `031ed680...` and the r17-wi3 module `40f26415...` must not appear as current `forward_module`; old aggregate `23eab867...` must not appear as current `source_aggregate`.
2. **`independently_accepted=true`** is supportable only because this independent review covers the new module, the inventory, the arithmetic and the method limits. The new acceptance must pin this review's markdown and JSON. If it also covers the r17i consumer/PREPARE/recipe closure, a separate G1b closure review by a different session is additionally required before that broader claim.
3. **`method_adopted_by_root=true`** only if a separate root adoption record (not authored by the consumer) explicitly adopts the method for `5fe6d8c0` and `1a68e6a0`, and the new acceptance pins that record. The existing r17h `RESERVE-ADMISSION.json` already has `independently_accepted=true` and `method_adopted_by_root=true` while `accepted=false`; that mixed pattern must not be copied as proof of a new acceptance.
4. **`accepted=true` only after the root act.** The author/consumer must not self-assert it. It may be true in the new acceptance only if the new root adoption/sign record itself is `accepted=true` (or equivalent root acceptance) and is separately pinned. Until then it must remain `false`, as the r17d proposal remains `accepted=false`.
5. **The r17d proposal `c3323969...` stays proposal-only.** Keep it under `proposal`/`previous_review` with `accepted=false`, `independently_accepted=false`, `method_adopted_by_root=false`, `proposal_only=true`, and an explicit note that it pins r17-wi3 `40f26415...` and `23eab867...`. The new acceptance must not claim the proposal itself is accepted and must not use it as the `acceptance` pin.
6. **Aggregate provenance.** The module uses `AGGREGATE` only as a label and does not verify it. The `1a68e6a0...` claim must be pinned to the r17h independent review `e63169cb...` (and/or the signed numeric-freeze acceptance), not to this bounded review alone; this review did not recompute the 750-row source aggregate.
7. **Method limits and flags.** The new acceptance must retain the limits in section 4, `production_authorized=false`, `b1_acceptance=false`, `m1_complete=false`, and no `sufficient_bound`/`mathematical_bound=true`. The free-space figure remains a launch precondition, not a capacity measurement.
8. **Scope fence.** The current r17i directory contains only `FORWARD-CAPACITY.py`, `PRIVATE-IO.py`, `MODULE-DIFF-R17I.json`, and empty `lanes/full1/owner-home`/`rendered` directories. A method acceptance may be written after this G1 review, but no r17i lane/package acceptance is possible until the build-order closure files are present, G1b/G6 are satisfied, and a new dispatch order exists.

## Residual risk (all non-blocking for this bounded review)

- **r17i closure incompleteness.** The r17i lane/consumer/recipe/acceptance artifacts named by `ROOT-R17I-BUILD-02` are not present yet; only the module refresh is. G1b closure review, G6 root package acceptance, a new dispatch order, and one PREPARE remain.
- **Inventory provenance.** The 23 rows are unchanged and all pins verify, but the inventory's embedded `source_aggregate=23eab867...` and r11/r14 writer pins mean it is not a 1a68e6a0 recomputation. Label it as the r17d baseline plus r17h carry-forward.
- **Mixed existing pins.** The r17h full1 `RESERVE-ADMISSION.json` pins `031ed680...` and `c3323969...` while declaring `source_aggregate=1a68e6a0` and the two true booleans. A new r17i consumer must pin `5fe6d8c0`/`1a68e6a0` consistently in the acceptance, recipe and reserve.
- **Thin free margin.** 297,472,000 B for full1 on a shared volume; PREPARE re-measures and fails safely if the snapshot dips. This is not a capacity measurement.
- **No runtime evidence.** No PREPARE/lane/PG run was performed; the byte-correct module and delta_R=0 do not prove runtime or memory behavior.

## Authorization boundary

`root_acceptance=false`, `production_authorized=false`, `b1_acceptance=false`, `m1_complete=false`. This review does not sign the root adoption record, does not authorize PREPARE or execution, and does not accept the r17d proposal.
