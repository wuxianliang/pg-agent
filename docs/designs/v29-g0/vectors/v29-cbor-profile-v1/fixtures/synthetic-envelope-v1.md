# synthetic-envelope-v1 (test-only schema)

**Status:** synthetic spike fixture / not a V29 envelope definition / not a G0 contract artifact.  
**Schema id:** `synthetic-envelope-v1`  
**Profile:** `v29-cbor-profile-v1`  
**Purpose:** prove host canonicalization and the default-omission equivalence mechanism across two independent implementations.

This schema exists only for the CBOR-GOLDEN spike. It is not the v26 six-field envelope, is not a candidate V29 business envelope, and must not be used as a production receipt, evidence, admission, or step schema.

## 1. Logical schema

The root value MUST be a map. The closed field set is:

| Field | Required | Type | Default | Constraint |
|---|---|---|---|---|
| `v` | yes | unsigned integer | none | MUST equal `1` |
| `x` | no | boolean | `false` | no additional constraint |

No other fields are permitted.

## 2. Validation

After `v29-cbor-profile-v1` strict decoding succeeds:

1. The root MUST be a map. Otherwise reject with `schema_root_type`.
2. Every field name MUST be in `{v, x}`. Otherwise reject with `schema_unknown_field`.
3. `v` MUST be present. Otherwise reject with `schema_missing_required`.
4. `v` MUST be an unsigned integer. Otherwise reject with `schema_wrong_type`. If it is an unsigned integer but not `1`, reject with `schema_value_mismatch`.
5. If `x` is present, it MUST be a boolean. Otherwise reject with `schema_wrong_type`.

A null value is not accepted for either field. A negative integer is not an unsigned integer and is rejected for `v` with `schema_wrong_type`.

The map must already be in canonical profile key order before schema validation. The profile decoder rejects a non-canonical map; the schema layer never reorders, repairs, or deduplicates a map.

## 3. Canonical output and semantic normalization

The schema declares exactly one semantic normalization: `x` with value `false` is the default and is omitted from canonical output. If `x` is absent, it is treated as the default `false` and omitted. If `x` is `true`, it is non-default and is retained.

The canonical output is a map with:

- `v` = `1`;
- `x` = `true` only when the input explicitly set `x` to `true`;
- fields ordered by the profile's encoded-key-byte rule.

Because the encoded key for `v` is `61 76` and the encoded key for `x` is `61 78`, canonical output order is `v` then `x`.

Canonical bytes:

| Logical value | Canonical CBOR hex |
|---|---|
| `{v: 1}` | `a1617601` |
| `{v: 1, x: false}` (normalized) | `a1617601` |
| `{v: 1, x: true}` | `a26176016178f5` |

## 4. Equivalence and non-equivalence

The following two profile-canonical inputs are semantically equivalent under this schema:

- `a1617601` (`v` present, `x` absent);
- `a26176016178f4` (`v` present, `x: false`).

Both MUST normalize to the host canonical bytes `a1617601` and therefore to the same SHA-256 digest.

The following are NOT equivalent inputs and MUST be rejected before entering any equivalence set:

- `a161761801` — non-shortest integer encoding of `v = 1`;
- `a2617601617601` — duplicate key `v`;
- `a26178f4617601` — map keys in non-canonical order (`x` before `v`).

Equivalence is a property of schema-valid, profile-canonical inputs only. Invalid encodings are never repaired into the equivalence relation.

## 5. Digest boundary

The digest is computed over the host canonical bytes produced after schema validation and normalization, not over the guest raw bytes. For the equivalent inputs above, the raw bytes differ but the canonical bytes and digest are identical. This is the behavior the spike verifies.

The synthetic schema does not define any production digest domain and does not authorize any V29 receipt or evidence schema change.
