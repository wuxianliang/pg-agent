# Z2 M2 drift register

Status: generated from the final M2 matrix run. A `pass` runner result means the evidence matrix is complete and root causes are non-empty where required; it does not erase any fail cell listed here.

## Cross-language drift

- None observed in the final run: Rust and Swift either emitted bit-identical acceptance bytes or the same controlled rejection class for every applicable cell.

## Spec-conformance drift

- None observed in the final run: every implementation cell matched the pre-fixed expected bytes or expected rejection class.

## Candidate capability / explicit value-domain differences

- **Full non-negative uint64 at unprojected paths** — classification: profile explicit prohibition + candidate capability difference. CBOR major type 0 natively admits complete uint64; JSON number tokens in this profile admit only the exact ordinary integer domain, so undeclared paths reject values above `2^53-1`. Cases: `m2-envelope-unprojected-u18446744073709551615`, `m2-envelope-unprojected-u9007199254740992`, `m2-int-format-u18446744073709551615`, `m2-int-format-u9007199254740992`, `m2-json-number-uint-safe-plus-one`, `m2-json-number-uint64-max-as-number`.
- **Full uint64 at `/generation`** — classification: schema-declared projection / candidate physical representation difference. CBOR carries major type 0 uint64; JSON carries an ASCII decimal string only because fixture schema declares `/generation` as uint64-or-null. Cases: `m2-envelope-generation-u18446744073709551615`, `m2-envelope-generation-u9007199254740992`.
- **Negative integers below `-(2^53-1)`** — classification: profile explicit prohibition, not CBOR incapacity. CBOR major type 1 physically has wider negative capacity, but this spike profile conservatively excludes those values; JSON excludes them through the same explicit value-domain rule. Cases: `m2-int-format-negative-beyond-safe`, `m2-cbor-int-negative-beyond-safe`, `m2-cbor-int-negative-major1-max`.
- **Floating point** — classification: profile explicit prohibition in both candidates. Half/single/double -0.0, NaN, ±Inf, subnormals, decimal/exponent tokens, and non-JSON NaN/Infinity spellings are rejected rather than normalized. Cases: `m2-cbor-float-double-minus-inf`, `m2-cbor-float-double-nan`, `m2-cbor-float-double-negative-zero`, `m2-cbor-float-double-plus-inf`, `m2-cbor-float-double-subnormal`, `m2-cbor-float-half-minus-inf`, `m2-cbor-float-half-nan`, `m2-cbor-float-half-negative-zero`, `m2-cbor-float-half-plus-inf`, `m2-cbor-float-half-subnormal`, `m2-cbor-float-single-minus-inf`, `m2-cbor-float-single-nan`, `m2-cbor-float-single-negative-zero`, `m2-cbor-float-single-plus-inf`, `m2-cbor-float-single-subnormal`, `m2-json-number-bare-fraction`, `m2-json-number-decimal`, `m2-json-number-exponent`, `m2-json-number-minus-infinity`, `m2-json-number-nan`, `m2-json-number-negative-zero`, `m2-json-number-plus-infinity`.
- **Bytes payload** — classification: candidate physical representation difference. CBOR uses major type 2 bytes natively; JSON admits bytes only at schema-declared base64url-no-padding projection paths and rejects padding, non-alphabet input, length mod 4 = 1, and non-zero tail bits. Cases: `m2-envelope-result-bytes-00`, `m2-envelope-result-bytes-0000`, `m2-envelope-result-bytes-000000`, `m2-envelope-result-bytes-empty`, `m2-envelope-result-bytes-ff1041`, `m2-envelope-unprojected-bytes-locator`, `m2-json-projection-result-A`, `m2-json-projection-result-AAB`, `m2-json-projection-result-AApadpad`, `m2-json-projection-result-AB`, `m2-json-projection-result-Abang`.
- **Object key ordering** — classification: spec-defined deterministic ordering difference. CBOR sorts by the complete deterministic encoding of each key; JCS sorts by unescaped UTF-16 code units. NFC/NFD remain distinct scalar sequences in both candidates. Cases: `m2-keyorder-nonbmp-utf16-vs-cbor`, `m2-keyorder-rfc8785-subset`, `m2-unicode-nfc-nfd-scalar-fidelity`, `m2-cbor-keyorder-ascii-utf8-order`, `m2-cbor-keyorder-nonbmp-wrong-order`, `m2-json-keyorder-nonbmp-wrong-order`.

## Coordinator correction and repair log

- M1 post-review correction (2026-12-04): the first CBOR profile text incorrectly implied ordinary positive integers were limited to `2^53-1`, while both CBOR implementations correctly accepted full uint64 major type 0. This was a documentation/domain-statement mismatch corrected before M2, not an implementation drift and not a reason to downgrade CBOR.
- M2 corpus erratum 001: the first run had exactly two spec-conformance fail cells for `m2-json-schema-generation-negative` because the pre-fixed JSON expectation was mis-layered as `schema-generation-shape`. Both implementations controlled-rejected as `schema-projection-generation` and agreed with each other. Profile layering (projection before schema validation) shows the corpus annotation, not the implementations, was wrong. The corrected corpus records this erratum and the pre-correction facts are archived at `v26/z2/evidence/m2-run1-corpus-erratum-evidence.json`.
- Post-review harness hardening (2026-12-04): review identified evidence-collection risks in the harness itself — invalid wire codec enums could produce misleading not-applicable/extra cells, M1 fixed output paths could read stale files, automatic failure attribution could overstate an implementation bug, and a changed Swift probe could leave stale evidence. These were harness integrity issues, not codec candidate drift; they were fixed before the final run without changing any pre-fixed expected bytes/rejection classes. The final matrix still shows zero codec implementation bugs.
- Implementation repair log: zero codec implementation bugs were observed in the final M2 run; no codec implementation repair was needed. If a bug is found and fixed in a subsequent run, this section must retain the before/after facts rather than rewriting history.

## Protocol completeness

- missing cells: 0
- empty root causes: 0
- fail cells recorded: 0
