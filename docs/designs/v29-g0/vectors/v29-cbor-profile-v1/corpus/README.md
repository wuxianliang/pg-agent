# CBOR-GOLDEN corpus

This directory is the candidate golden corpus for the `v29-cbor-profile-v1` spike. It is not a G0 freeze artifact and must not be treated as a V29 gate vector set until the profile and vectors go through the G0 change flow.

## Layout

- `positive/profile.json`: accepted profile-level CBOR values and canonical bytes.
- `positive/envelope.json`: accepted inputs for the test-only `synthetic-envelope-v1` schema.
- `negative/profile.json`: rejected profile-level inputs with expected error categories.
- `negative/envelope.json`: rejected synthetic-envelope inputs, including schema errors.
- `equivalent/envelope.json`: the default-omission equivalence group, non-equivalent pairs, and rejected counterexamples.
- `error-categories.json`: machine-readable list of the rejection categories.

## Case fields

Each case contains:

- `id`: stable case id;
- `description`: human-readable purpose;
- `layer`: `profile` or `envelope`;
- `input`: either `{"hex": "..."}` for a literal wire input or a simple `construct` recipe for a repetitive boundary input;
- `input_len` and `input_sha256`: identity of the materialized input bytes;
- `expected_canonical` (positive cases only): either `{"hex": "..."}` or `{"equals_input": true}`;
- `expected_canonical_len` and `expected_canonical_sha256` (positive cases only);
- `expected_error` (negative cases only): required rejection category;
- `provenance`: `manual` or `constructed_independent`;
- `coverage`: short coverage tags.

## Provenance

Base golden bytes are written manually from the candidate profile rules (integer and negative-integer boundaries, simple values, UTF-8 examples, map ordering, envelope normalization, non-shortest forms, indefinite forms, duplicate keys, malformed UTF-8, floats, tags, simple values, truncated and trailing inputs, and schema errors). Repetitive length and resource-boundary cases are constructed by explicit recipes in `spike_common.py` (prefix bytes plus repeated payload, nested arrays, or map entries with explicit headers). The expected canonical bytes for those cases are the constructed canonical inputs themselves, not output produced by either implementation under test.

The harness verifies `input_len`, `input_sha256`, `expected_canonical_len`, and `expected_canonical_sha256` for every case. It invokes both implementations independently and checks canonical bytes, digests, rejection categories, and round-trip stability.

## Counts at authoring time

- positive profile cases: 57
- positive envelope cases: 3
- negative profile cases: 106
- negative envelope cases: 33
- equivalence groups: 1 (2 referenced members)
- non-equivalence pairs: 1
- rejected counterexamples: 3

## Commands

From `v29/.scratch/g5-spikes/cbor-golden/`:

```bash
python3 run.py all --run-id <run-id>
```
