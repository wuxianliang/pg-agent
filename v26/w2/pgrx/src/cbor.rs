use crate::util::sha256_hex;

fn encode_major_type(out: &mut Vec<u8>, major: u8, value: u64) {
    let prefix = major << 5;
    if value < 24 {
        out.push(prefix | value as u8);
    } else if value <= u8::MAX as u64 {
        out.push(prefix | 24);
        out.push(value as u8);
    } else if value <= u16::MAX as u64 {
        out.push(prefix | 25);
        out.extend_from_slice(&(value as u16).to_be_bytes());
    } else if value <= u32::MAX as u64 {
        out.push(prefix | 26);
        out.extend_from_slice(&(value as u32).to_be_bytes());
    } else {
        out.push(prefix | 27);
        out.extend_from_slice(&value.to_be_bytes());
    }
}

fn encode_uint(out: &mut Vec<u8>, value: u64) {
    encode_major_type(out, 0, value);
}

fn encode_bytes(out: &mut Vec<u8>, bytes: &[u8]) {
    encode_major_type(out, 2, bytes.len() as u64);
    out.extend_from_slice(bytes);
}

fn encode_text(out: &mut Vec<u8>, text: &str) {
    encode_major_type(out, 3, text.len() as u64);
    out.extend_from_slice(text.as_bytes());
}

fn encode_array_len(out: &mut Vec<u8>, len: u64) {
    encode_major_type(out, 4, len);
}

fn encode_map_len(out: &mut Vec<u8>, len: u64) {
    encode_major_type(out, 5, len);
}

/// Build the exact logical-schemas-v2 §7.3 preimage:
/// ["pgagent-envelope-cbor-v1", "pgagent-output-hash-schema-v1", [branch, body]]
///
/// This encoder covers only the closed shapes needed by W2 receipts.  Map keys
/// are emitted in canonical lexicographic order for the branch-1 shape; the
/// branch-0 shape has exactly one key.  Integers and lengths use shortest-form
/// CBOR.  The returned usize is the preimage byte length used as the W2 spike
/// serialization-byte accounting value.
fn encode_preimage(branch: u64, body_encoder: impl FnOnce(&mut Vec<u8>)) -> Vec<u8> {
    let mut out = Vec::new();
    encode_array_len(&mut out, 3);
    encode_text(&mut out, "pgagent-envelope-cbor-v1");
    encode_text(&mut out, "pgagent-output-hash-schema-v1");
    encode_array_len(&mut out, 2);
    encode_uint(&mut out, branch);
    body_encoder(&mut out);
    out
}

pub fn outcome_preimage_and_hash(output: &[u8]) -> (Vec<u8>, String) {
    let preimage = encode_preimage(0, |out| {
        encode_map_len(out, 1);
        encode_text(out, "result");
        encode_bytes(out, output);
    });
    let hash = sha256_hex(&preimage);
    (preimage, hash)
}

/// Build the W2 spike-local input-hash preimage frozen in v26/w2/README.md
/// §2.5:
/// ["pgagent-w2-input-hash-spike-v1", "execute_step", artifact_digest,
///  abi_version, input_bytes, []]
///
/// This is deliberately not the production input_hash contract.  It is a
/// domain-separated fixture formula binding operation, artifact/ABI and the
/// complete original input bytes, with an explicit empty array recording that
/// the W2 zero-import slice has no target/generation/pin binding.
pub fn input_preimage_and_hash(
    artifact_digest: &str,
    abi_version: &str,
    input: &[u8],
) -> (Vec<u8>, String) {
    let mut preimage = Vec::new();
    encode_array_len(&mut preimage, 6);
    encode_text(&mut preimage, "pgagent-w2-input-hash-spike-v1");
    encode_text(&mut preimage, "execute_step");
    encode_text(&mut preimage, artifact_digest);
    encode_text(&mut preimage, abi_version);
    encode_bytes(&mut preimage, input);
    encode_array_len(&mut preimage, 0);
    let hash = sha256_hex(&preimage);
    (preimage, hash)
}

pub fn typed_error_preimage_and_hash(code: &str, detail: &[u8]) -> (Vec<u8>, String) {
    let preimage = encode_preimage(1, |out| {
        encode_map_len(out, 2);
        encode_text(out, "code");
        encode_text(out, code);
        encode_text(out, "detail");
        encode_bytes(out, detail);
    });
    let hash = sha256_hex(&preimage);
    (preimage, hash)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::util::hex_encode;

    #[test]
    fn empty_success_preimage_is_exact() {
        let (preimage, hash) = outcome_preimage_and_hash(b"");
        // Independently transcribed canonical bytes for:
        // ["pgagent-envelope-cbor-v1", "pgagent-output-hash-schema-v1",
        //  [0, {"result": h''}]]
        let expected_hex = concat!(
            "83781870676167656e742d656e76656c6f70652d63626f722d7631",
            "781d70676167656e742d6f75747075742d686173682d736368656d612d7631",
            "8200a166726573756c7440"
        );
        assert_eq!(hex_encode(&preimage), expected_hex);
        assert_eq!(
            hash,
            "d77f0329fd77ae0276fea02572a73a58f4684fa931091da7cffd6cd17bc3bf24"
        );
    }

    #[test]
    fn typed_error_preimage_is_exact() {
        let (preimage, hash) = typed_error_preimage_and_hash("guest_trap", b"");
        let expected_hex = concat!(
            "83781870676167656e742d656e76656c6f70652d63626f722d7631",
            "781d70676167656e742d6f75747075742d686173682d736368656d612d7631",
            "8201a264636f64656a67756573745f747261706664657461696c40"
        );
        assert_eq!(hex_encode(&preimage), expected_hex);
        assert_eq!(
            hash,
            "ee8dea4757ee3550f04c6b6552b84ba73e289c2f29ef8743d545996fa756c1f6"
        );
    }

    #[test]
    fn spike_input_preimage_is_exact() {
        let artifact = "0".repeat(64);
        let (preimage, hash) =
            input_preimage_and_hash(&artifact, "w2-pgagent-fiber-step-v1", b"\x01\x02");
        let expected_hex = concat!(
            "86781e70676167656e742d77322d696e7075742d686173682d7370696b652d7631",
            "6c657865637574655f73746570",
            "784030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030303030",
            "781877322d70676167656e742d66696265722d737465702d7631",
            "42010280"
        );
        assert_eq!(hex_encode(&preimage), expected_hex);
        assert_eq!(
            hash,
            "3a7c74bba2436a2b424ae8637de428bb6eba21d9215c270431fe633522b1748c"
        );
    }
}
