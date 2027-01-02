//! Zero-dependency Rust reference protocol and formal vector oracle for G9-2.
//!
//! Every expected status, byte string and budget identity asserted by the PG
//! formal gate (`v29/tests/test_g9_async_live.py` no-argument entry) is derived
//! here or checked against these functions. This crate does NOT execute Wasm or
//! impersonate a guest: guest execution in PG always runs the sealed AOT images
//! of the pinned E3 A/B components under real Wasmtime Store/Instance frames.

pub const CONTRACT_ID: &str = "pgagent:fiber-async@1.0.0#fiber";
pub const ADMISSION_PROFILE_ID: &str = "v29-wasm-async-admission-profile-v1";
pub const CHILD_PROFILE_ID: &str = "v29-wasm-async-admission-profile-v2";
pub const WIT_SHA256: &str = "2d19b45e9cd2b5c573d8d0875fafec8605b5a0bf6bff1562de2d321493884246";
pub const PROFILE_DIGEST: &str = "9086a3da9024c8b1a4739c447204555763ba2d4871578b8bc4fd326b4938a1e9";
pub const OP_REGISTRY_DIGEST: &str = "7d18042664abc074742b59125723ac0b3f143aca092199ac688b6d9e12679d18";

pub const COMPONENT_A_SHA256: &str = "3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973";
pub const COMPONENT_B_SHA256: &str = "715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd";

pub const MAX_CHILD_DEPTH: u32 = 2;
pub const MAX_CHILD_CALLS: u32 = 4;
pub const HANDLE_MAX: u64 = 4_294_967_295;
pub const CHILD_FUEL_SLICE: u64 = 20_000_000;
pub const PAYLOAD_LIMIT: usize = 65_536;
pub const ROOT_BUDGET_MS: u64 = 2_000;

pub const ERROR_FRAME_VERSION: u8 = 1;
pub const ERROR_CODE_UNAVAILABLE: u16 = 7;

/// Host error frame: version(1) || code u16be || detail_len u32be || detail.
pub fn host_error_frame(code: u16, detail: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(7 + detail.len());
    out.push(ERROR_FRAME_VERSION);
    out.extend_from_slice(&code.to_be_bytes());
    out.extend_from_slice(&(detail.len() as u32).to_be_bytes());
    out.extend_from_slice(detail);
    out
}

/// Reference guest typed error frame: [1, 0, code] || len u32be || detail.
pub fn guest_typed_error(code: u8, detail: &[u8]) -> Vec<u8> {
    let mut out = vec![1u8, 0u8, code];
    out.extend_from_slice(&(detail.len() as u32).to_be_bytes());
    out.extend_from_slice(detail);
    out
}

/// Child completion envelope (tag, unused_fuel_be, body).
pub fn child_envelope(tag: u8, slice: u64, spent: u64, body: &[u8]) -> Vec<u8> {
    let refund = child_refund(tag, slice, spent);
    let mut out = Vec::with_capacity(9 + body.len());
    out.push(tag);
    out.extend_from_slice(&refund.to_be_bytes());
    out.extend_from_slice(body);
    out
}

/// Unused reservation refunded on success only; non-success never refunds.
pub fn child_refund(tag: u8, slice: u64, spent: u64) -> u64 {
    match tag {
        0 => slice.saturating_sub(spent),
        _ => 0,
    }
}

/// Canonical query reply bytes from `service_query`: tag(1) || row_count u32be || (i32be,i32be)*.
pub fn query_wire(rows: &[(i32, i32)]) -> Vec<u8> {
    let mut out = Vec::with_capacity(5 + 8 * rows.len());
    out.push(1);
    out.extend_from_slice(&(rows.len() as u32).to_be_bytes());
    for (a, b) in rows {
        out.extend_from_slice(&a.to_be_bytes());
        out.extend_from_slice(&b.to_be_bytes());
    }
    out
}

pub fn expected_echo() -> (u8, Vec<u8>) {
    (0, b"\xb0abc".to_vec())
}

/// Input that asks parent A to invoke child op=1 on payload mapped by guest (`[1,..]` -> `[0,..]`).
pub fn child_invoke_input() -> Vec<u8> {
    b"\x01AB".to_vec()
}

pub fn expected_v1_invoke_echo() -> (u8, Vec<u8>) {
    // v1 host echo returns mapped input [0,'A','B'], guest A prepends 0xa0.
    (0, b"\xa0\x00AB".to_vec())
}

pub fn expected_child_step_reply() -> (u8, Vec<u8>) {
    // Child B.step([0,'A','B']) -> [0xb0,'A','B'], parent A prepends 0xa0.
    (0, b"\xa0\xb0AB".to_vec())
}

/// Parent tag 15 -> maps to 14 and invokes child; child tag 14 strips tag and runs real query(1, params).
pub fn child_query_input() -> Vec<u8> {
    let mut v = vec![0x0fu8, 0x01];
    v.extend_from_slice(&7i32.to_be_bytes());
    v.extend_from_slice(&1i32.to_be_bytes());
    v
}

/// Params after child strips its tag byte: version(1)=1 || owner_key(7) || row_id_gt(1).
pub fn child_query_params() -> Vec<u8> {
    let mut v = vec![1u8];
    v.extend_from_slice(&7i32.to_be_bytes());
    v.extend_from_slice(&1i32.to_be_bytes());
    v
}

pub fn expected_child_query_reply() -> (u8, Vec<u8>) {
    let rows = [(2, 22), (3, 33)];
    let mut payload = vec![0x99u8, 0x88u8];
    payload.extend_from_slice(&query_wire(&rows));
    (0, payload)
}

/// Child B.step([3]) -> guest typed error(3) -> parent propagates verbatim with status 1.
pub fn expected_child_typed_error() -> (u8, Vec<u8>) {
    (1, guest_typed_error(3, &[]))
}

pub fn expected_future_value() -> u32 {
    41u32
}

pub fn expected_future_consumed() -> u32 {
    expected_future_value() + 1
}

pub fn expected_future_wire() -> Vec<u8> {
    expected_future_consumed().to_le_bytes().to_vec()
}

pub fn quiescent_reason() -> Vec<u8> {
    b"driver_no_wake".to_vec()
}

pub fn stream_chunks() -> Vec<Vec<u8>> {
    vec![b"abc".to_vec(), b"defgh".to_vec(), b"ijkl".to_vec(), b"mnop".to_vec()]
}

pub fn stream_grains() -> Vec<u32> {
    vec![1, 2, 7, 16]
}

pub fn expected_stream_bytes() -> Vec<u8> {
    stream_chunks().into_iter().flatten().collect()
}

pub const EARLY_CLOSE_CHUNK_COUNT: u32 = 2;
pub const SELF_WAKE_COUNT: u32 = 8;
pub const STREAM_TRACE_MAGIC: &[u8; 4] = b"G9TR";

pub fn early_close_chunks() -> Vec<Vec<u8>> {
    vec![b"abc".to_vec(), b"defgh".to_vec()]
}

pub fn expected_early_close_bytes() -> Vec<u8> {
    early_close_chunks().into_iter().flatten().collect()
}

pub fn stream_trace_header_len(output_len: usize) -> usize {
    4 + 4 + output_len + 9 * 4
}

pub fn hex_lower(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        s.push(HEX[(b >> 4) as usize] as char);
        s.push(HEX[(b & 0x0f) as usize] as char);
    }
    s
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    hex_lower(&sha256(bytes))
}

// FIPS 180-4 SHA-256 (pure Rust, zero dependencies).
const K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

pub fn sha256(data: &[u8]) -> [u8; 32] {
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];
    let bit_len = (data.len() as u64).wrapping_mul(8);
    let mut padded = data.to_vec();
    padded.push(0x80);
    while padded.len() % 64 != 56 {
        padded.push(0);
    }
    padded.extend_from_slice(&bit_len.to_be_bytes());
    for chunk in padded.chunks_exact(64) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([chunk[4 * i], chunk[4 * i + 1], chunk[4 * i + 2], chunk[4 * i + 3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let temp1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let temp2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(temp1);
            d = c;
            c = b;
            b = a;
            a = temp1.wrapping_add(temp2);
        }
        h[0] = h[0].wrapping_add(a);
        h[1] = h[1].wrapping_add(b);
        h[2] = h[2].wrapping_add(c);
        h[3] = h[3].wrapping_add(d);
        h[4] = h[4].wrapping_add(e);
        h[5] = h[5].wrapping_add(f);
        h[6] = h[6].wrapping_add(g);
        h[7] = h[7].wrapping_add(hh);
    }
    let mut out = [0u8; 32];
    for i in 0..8 {
        out[4 * i..4 * i + 4].copy_from_slice(&h[i].to_be_bytes());
    }
    out
}

pub fn compute_profile_digest(domain: &[u8], canonical_json: &[u8]) -> String {
    let mut v = domain.to_vec();
    v.extend_from_slice(canonical_json);
    sha256_hex(&v)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sha256_nist_known_answers() {
        assert_eq!(sha256_hex(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert_eq!(sha256_hex(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        assert_eq!(
            sha256_hex(b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"),
            "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"
        );
    }

    #[test]
    fn domain_separated_profile_and_op_digests_match_frozen_pins() {
        let op_canon = b"{\"1\":{\"kind\":\"child.step\",\"op_code\":1,\"requires_capability\":\"invoke.child\",\"target_export\":\"step\"},\"4\":{\"kind\":\"host.yield\",\"op_code\":4,\"requires_capability\":\"invoke\",\"target_export\":null}}";
        assert_eq!(
            compute_profile_digest(b"v29-g9-child-op-registry-v1\x00", op_canon),
            OP_REGISTRY_DIGEST
        );
        let core = include_str!("profile_core_canon.json");
        assert_eq!(
            compute_profile_digest(b"v29-g9-async-child-profile-v2\x00", core.trim().as_bytes()),
            PROFILE_DIGEST
        );
    }

    #[test]
    fn protocol_encodings_match_wire_contracts() {
        assert_eq!(host_error_frame(ERROR_CODE_UNAVAILABLE, b"ab"), vec![1, 0, 7, 0, 0, 0, 2, b'a', b'b']);
        assert_eq!(guest_typed_error(3, &[]), vec![1, 0, 3, 0, 0, 0, 0]);
        assert_eq!(child_refund(0, 20_000_000, 1_000_000), 19_000_000);
        assert_eq!(child_refund(1, 20_000_000, 1_000_000), 0);
        assert_eq!(child_refund(2, 20_000_000, 1_000_000), 0);
        let env = child_envelope(1, 20_000_000, 500_000, &[9]);
        assert_eq!(env, vec![1, 0, 0, 0, 0, 0, 0, 0, 0, 9]);
        assert_eq!(query_wire(&[(2, 22), (3, 33)]), {
            let mut v = vec![1, 0, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0, 22, 0, 0, 0, 3, 0, 0, 0, 33];
            assert_eq!(v.len(), 21);
            v.shrink_to_fit();
            v
        });
        assert_eq!(expected_child_typed_error().1, guest_typed_error(3, &[]));
        assert_eq!(expected_stream_bytes(), b"abcdefghijklmnop");
        assert_eq!(expected_early_close_bytes(), b"abcdefgh");
        assert_eq!(EARLY_CLOSE_CHUNK_COUNT, early_close_chunks().len() as u32);
        assert_eq!(STREAM_TRACE_MAGIC, b"G9TR");
        assert_eq!(stream_trace_header_len(16), 4 + 4 + 16 + 36);
        assert_eq!(SELF_WAKE_COUNT, 8);
        assert_eq!(expected_future_wire(), vec![42, 0, 0, 0]);
        assert_eq!(expected_child_query_reply().1[0..2], [0x99, 0x88]);
        assert_eq!(child_query_params(), vec![1, 0, 0, 0, 7, 0, 0, 0, 1]);
    }
}
