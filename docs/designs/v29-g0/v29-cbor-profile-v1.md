# v29-cbor-profile-v1 (candidate)

**Status:** experimental candidate / not frozen / not a G0 contract artifact.  
**Profile id:** `v29-cbor-profile-v1`  
**Scope:** strict deterministic CBOR input domain, strict decoding, and canonical encoding for V29 host canonicalization.  
**This is not:** an upgrade of the v26 `pgagent-envelope-cbor-v1` six-field envelope, a canonical-JSON encoding, ACT dCBOR, a production envelope schema, or a receipt-commitment contract.

## 1. Purpose and independence

This candidate defines an independent CBOR profile for the V29 host canonicalization path. It does not derive CBOR bytes from JSON, does not reuse the v26 six-field envelope, and does not adopt v26 vectors as V29 gate answers. The profile is intentionally narrower than general CBOR: every input must already be deterministic and canonical under these rules, and a schema may only add schema-level validation and explicitly declared semantic normalization.

The profile has two layers:

1. **Format layer:** resource limits, strict decoding, and canonical encoding of the accepted CBOR data model.
2. **Schema layer:** a versioned, closed schema validates the decoded value and may normalize only semantics explicitly declared by that schema. The synthetic envelope in `synthetic-envelope-v1.md` is a test-only schema for this spike.

The profile itself never performs semantic normalization. In particular it never treats two different canonical encodings as equivalent, never drops fields, never ignores unknown fields, never converts floats to integers, never repairs UTF-8, and never performs Unicode normalization.

## 2. Accepted data model

The format layer accepts only the following data items:

| Data item | Accepted domain | Canonical encoding rule |
|---|---|---|
| Unsigned integer | `0 .. 2^64-1` | major type 0; shortest form |
| Negative integer | `-2^63 .. -1` | major type 1 with argument `n = -1 - value`; shortest form |
| Byte string | any finite octet sequence, including empty | major type 2, definite length, shortest length form |
| Text string | strict UTF-8 Unicode scalar sequence, including empty | major type 3, definite length, shortest length form, UTF-8 bytes preserved exactly |
| Array | finite sequence of accepted data items, including empty | major type 4, definite length, shortest length form |
| Map | finite sequence of text-string-key pairs, including empty | major type 5, definite length, shortest length form; keys sorted by encoded key bytes |
| Boolean | `false`, `true` | `f4`, `f5` |
| Null | `null` | `f6` |

Boolean and null are data items in the profile, but a schema decides whether a given field permits them. The profile itself does not grant schema acceptance.

Text strings are validated as strict UTF-8. No NFC, NFD, NFKC, NFKD, case folding, or other Unicode normalization is performed. Canonically distinct scalar sequences remain distinct values even if a Unicode normalization would make them equal.

Byte strings are arbitrary octets and are not interpreted as text or UTF-8.

## 3. Strict decoding rules

A decoder MUST enforce all of the following before returning a value.

### 3.1 Integers and lengths

1. Unsigned integers use major type 0. Negative integers use major type 1 with argument `n = -1 - value`.
2. The accepted ranges are `0 .. 2^64-1` for major type 0 and `-2^63 .. -1` for major type 1. A negative value below `-2^63` is rejected.
3. Integers and lengths MUST use the shortest form:
   - values `0 .. 23` use additional information `0 .. 23`;
   - values `24 .. 255` use additional information `24` plus one byte;
   - values `256 .. 65535` use additional information `25` plus two bytes;
   - values `65536 .. 2^32-1` use additional information `26` plus four bytes;
   - values `2^32 .. 2^64-1` use additional information `27` plus eight bytes.
4. A wider form for a value that fits a shorter form is rejected with `non_shortest_encoding`. This applies to integers and to byte-string, text-string, array, and map lengths.
5. Additional information `28`, `29`, and `30` are rejected with `invalid_additional_info`. Additional information `31` is rejected with `invalid_additional_info` for major types 0 and 1, with `indefinite_length` for major types 2, 3, 4, and 5, and with `simple_forbidden` for major type 7 (break).

### 3.2 Byte and text strings

1. Byte and text strings MUST use definite length. Indefinite-length strings are rejected with `indefinite_length`.
2. A text string's length is its UTF-8 byte length, not its Unicode scalar count.
3. Text string bytes MUST be strict UTF-8. Invalid continuations, overlong forms, surrogate code points, values above U+10FFFF, and truncated multibyte sequences are rejected with `invalid_utf8`.
4. Text strings MUST NOT be normalized. The decoder returns the exact Unicode scalar sequence encoded by the input bytes.

### 3.3 Arrays and maps

1. Arrays and maps MUST use definite length. Indefinite-length arrays and maps are rejected with `indefinite_length`.
2. Every map key MUST be a text string. Any other key type is rejected with `map_key_type`.
3. Map keys MUST be in ascending unsigned byte order of their complete canonical key encodings. The comparison is on the full encoded key bytes, not on the bare UTF-8 text and not on the decoded scalar sequence. A map whose keys are not in ascending order is rejected with `map_key_order`.
4. Duplicate keys MUST be rejected with `duplicate_key`. Duplicate detection MUST happen before constructing any ordinary dictionary or last-write-wins map. A duplicate key is never repaired, deduplicated, or resolved by overwrite.
5. Map entries are decoded as pairs. The decoder MUST NOT use a host-language map to detect duplicates or to reorder keys.

### 3.4 Forbidden CBOR types

1. All floating-point items of every width (half, single, double) are rejected with `float_forbidden`. This includes NaN, positive and negative infinity, negative zero, subnormals, and floats whose mathematical value is an integer.
2. All tags are rejected. Major type 6 with tag number 2 or 3 (positive and negative bignums) is rejected with `bignum_forbidden`; every other tag is rejected with `tag_forbidden`.
3. `undefined` (`f7`), every simple value other than `false`, `true`, and `null`, and a stray break (`ff`) are rejected with `simple_forbidden`.
4. Bignum semantics are never accepted. The unsigned integer range is exactly the major type 0 `uint64` range; a larger value must not be represented through tag 2.

### 3.5 Input completeness

1. Exactly one top-level data item is allowed.
2. Bytes after the first complete top-level item are rejected with `trailing_bytes`. This includes a second valid top-level item and trailing zero bytes.
3. An empty input is rejected with `truncated`.
4. A declared item, length, content byte, array element, map key, or map value that runs past the end of the input is rejected with `truncated`.

## 4. Resource limits

These limits are experimental candidate limits for this spike, not final V29 business limits. They are enforced at the format layer before schema validation.

| Limit | Value | Enforcement |
|---|---|---|
| Input size | `1,048,576` bytes (1 MiB) | Reject `resource_input_size` before decoding when the input length exceeds the limit. |
| Container nesting depth | `32` | A scalar at the root has depth 0. Each array or map increments depth by 1; a root container has depth 1. Reject `resource_depth` when a container would have depth 33 or more. |
| Total decoded nodes | `65,536` | Every decoded data item counts as one node, including the root, every map key, and every map value. Reject `resource_node_limit` when the count would exceed the limit. |

Before allocating storage for a declared string, array, or map, the decoder MUST check the declared length against the remaining input bytes and, for containers, the minimum additional node count against the remaining node budget. For an array of declared length `n`, the minimum additional node count is `n`; for a map of declared length `n`, it is `2*n` (keys plus values). A declared length that would exceed the node budget is rejected with `resource_node_limit` even if the input is also truncated. A declared length within the node budget but larger than the remaining input is rejected with `truncated`.

The node count includes map keys. A map with `n` scalar keys and scalar values contributes `1 + 2*n` nodes including the root map.

## 5. Canonical encoding

The canonical encoder emits the shortest deterministic form of the decoded value.

1. Integers use major type 0 or 1 with the shortest argument form.
2. Byte strings, text strings, arrays, and maps use definite lengths and shortest length forms.
3. Text strings are emitted as their exact UTF-8 bytes. No normalization is applied.
4. Arrays are emitted in their decoded order.
5. Maps are emitted with entries in ascending unsigned byte order of the complete encoded key bytes. Map keys are text strings. Duplicate keys cannot reach the encoder because strict decoding rejects them.
6. `false`, `true`, and `null` are emitted as `f4`, `f5`, and `f6` when the schema permits them.
7. The encoder MUST NOT depend on host-language map iteration order, hash-table order, pointers, object identities, Store-local handles, or resource indices.
8. Encoding a value that strict decoding accepted MUST produce bytes that strict decoding accepts again and that re-encode to the same bytes.

Schema-aware canonicalization is a separate step. A schema may declare semantic normalization, but only within the accepted domain and only for explicitly named fields. The profile itself does not declare any semantic normalization. The synthetic envelope declares exactly one normalization: an optional boolean field `x` with default `false` is omitted from canonical output when its value is the default.

## 6. Host canonicalization pipeline

The V29 host path is:

```text
guest raw CBOR bytes
  -> resource/integrity gate (input size)
  -> strict decode under this profile
  -> envelope schema validation
  -> schema-declared semantic normalization (if any)
  -> host deterministic encoding
  -> host canonical bytes
  -> digest / subsequent receipt or evidence commitment
```

The digest input MUST be the host canonical bytes, never the guest raw bytes. For this spike, the candidate digest function is `SHA-256(host canonical bytes)` encoded as lowercase hexadecimal. This is an experiment-local digest definition, not a frozen V29 receipt domain.

The host path MUST reject, not repair:

- duplicate keys, including last-write-wins maps;
- non-shortest integer or length encodings;
- non-canonical map order;
- indefinite-length strings, arrays, or maps;
- malformed UTF-8 or Unicode normalization attempts;
- floats, NaN, infinity, negative zero, and float-to-integer conversion;
- tags, bignums, undefined, and other simple values;
- unknown envelope fields, missing required fields, wrong field types, and unsupported field values;
- trailing bytes and multiple top-level items;
- inputs that exceed the resource limits;
- any Store-local handle, pointer, resource index, or host object identity in a canonical payload.

## 7. Rejection categories

The following category names are part of this candidate profile for test reporting. Implementations MUST return one of these names for a rejected input.

| Category | Meaning |
|---|---|
| `resource_input_size` | Input length exceeds 1 MiB. |
| `resource_depth` | Container nesting depth exceeds 32. |
| `resource_node_limit` | Total decoded nodes exceed 65,536. |
| `truncated` | Input ends before a declared item, length, content, element, key, or value completes. |
| `trailing_bytes` | Bytes remain after the first complete top-level item. |
| `indefinite_length` | Indefinite-length string, array, or map. |
| `invalid_additional_info` | Reserved additional information 28, 29, or 30, or major type 0/1 with additional information 31. |
| `non_shortest_encoding` | Integer or length uses a wider form than necessary. |
| `integer_out_of_range` | Negative integer is below `-2^63`. |
| `invalid_utf8` | Text string bytes are not strict UTF-8. |
| `map_key_type` | Map key is not a text string. |
| `duplicate_key` | Map contains a repeated key. |
| `map_key_order` | Map keys are not in ascending unsigned byte order of complete encoded key bytes. |
| `float_forbidden` | Any floating-point item, including NaN, infinity, and negative zero. |
| `tag_forbidden` | Tag other than bignum tag 2 or 3. |
| `bignum_forbidden` | Tag 2 or tag 3. |
| `simple_forbidden` | Undefined, another simple value, or a stray break. |
| `schema_root_type` | Envelope root is not a map. |
| `schema_unknown_field` | Envelope contains a field outside the closed schema. |
| `schema_missing_required` | Envelope is missing a required field. |
| `schema_wrong_type` | Envelope field has the wrong type. |
| `schema_value_mismatch` | Envelope field has the right type but an unsupported value. |

### 7.1 Check order

For deterministic category reporting, implementations use this order:

1. Reject an over-limit input with `resource_input_size` before decoding.
2. Decode one top-level item. At the start of each item, count the node and reject `resource_node_limit` if over budget. For a container, check depth and reject `resource_depth` if over 32, then apply the declared-length node and remaining-input prechecks.
3. Reject trailing bytes with `trailing_bytes`.
4. For an envelope, validate the root type, then unknown fields, then missing required fields, then field types, then field values. Schema errors use the categories in the table above.

Within a map, check the key type first, then duplicate keys, then key order. Duplicate detection wins over key-order reporting for a repeated key.

## 8. Non-goals

- This profile is not an envelope schema and does not define V29 business fields.
- The synthetic envelope is not a V29 envelope definition.
- This profile is not a G0-frozen contract. It is a candidate produced by the CBOR-GOLDEN spike.
- This profile does not claim compatibility with ACT dCBOR or with any third-party canonical CBOR implementation.
- This profile does not decide the final receipt domain separation or the final V29 schema. It only fixes the strict deterministic CBOR input/canonical-output rules needed to compare implementations and to demonstrate host canonicalization.
- This profile does not authorize G5/G6/G7 implementation, does not create `v29/wasm/**`, and does not modify the v26 lineage.

## 9. G0 placement suggestion

The CBOR-GOLDEN spike recommends, for a later G0 change flow, an independent contract file at `docs/designs/v29-g0/v29-cbor-profile-v1.md` plus vectors under `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/`. The freeze index would pin the SHA-256 of the exact contract file bytes. The digest must be computed over the actual file bytes, not over a rendered Markdown view and not over a re-serialized JSON representation. This spike does not create or edit any G0 file.

## 10. Version history

| Date | Change |
|---|---|
| 2026-12-25 | Initial CBOR-GOLDEN candidate: strict deterministic input, canonical output, resource limits, error categories, and host canonicalization pipeline. |
