//! SHA-256 and domain-separated digest helpers for V25.
//!
//! `ticket_digest` and `outcome_digest` deliberately accept canonical bytes
//! rather than loosely typed JSON text. Callers must preserve the distinction
//! between exact wire bytes, canonical encodings, and raw artifact bytes.

use sha2::{Digest, Sha256};
use std::error::Error;
use std::fmt;
use std::str::FromStr;

pub const INPUT_BYTES_V1_DOMAIN: &[u8] = b"v25.input.v1\0";
pub const TICKET_V1_DOMAIN: &[u8] = b"v25.ticket.v1\0";
pub const OUTCOME_V1_DOMAIN: &[u8] = b"v25.outcome.v1\0";
pub const VECTOR_V1_DOMAIN: &[u8] = b"v25.vector.v1\0";

/// Binary SHA-256 digest with canonical lowercase hex formatting.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Sha256Digest([u8; 32]);

impl Sha256Digest {
    pub const fn from_bytes(bytes: [u8; 32]) -> Self {
        Self(bytes)
    }

    pub const fn as_bytes(&self) -> &[u8; 32] {
        &self.0
    }

    /// Return the canonical lowercase 64-character hexadecimal representation.
    pub fn to_hex(self) -> String {
        const HEX: &[u8; 16] = b"0123456789abcdef";
        let mut output = String::with_capacity(64);
        for byte in self.0 {
            output.push(HEX[(byte >> 4) as usize] as char);
            output.push(HEX[(byte & 0x0f) as usize] as char);
        }
        output
    }

    pub fn from_hex(value: &str) -> Result<Self, DigestHexError> {
        let bytes = value.as_bytes();
        if bytes.len() != 64 {
            return Err(DigestHexError::InvalidLength);
        }
        let mut digest = [0u8; 32];
        for (index, pair) in bytes.chunks_exact(2).enumerate() {
            let high = hex_value(pair[0]).ok_or(DigestHexError::InvalidCharacter)?;
            let low = hex_value(pair[1]).ok_or(DigestHexError::InvalidCharacter)?;
            digest[index] = (high << 4) | low;
        }
        Ok(Self(digest))
    }
}

impl fmt::Display for Sha256Digest {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.to_hex())
    }
}

impl FromStr for Sha256Digest {
    type Err = DigestHexError;

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        Self::from_hex(value)
    }
}

impl From<[u8; 32]> for Sha256Digest {
    fn from(bytes: [u8; 32]) -> Self {
        Self::from_bytes(bytes)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DigestHexError {
    InvalidLength,
    InvalidCharacter,
}

impl fmt::Display for DigestHexError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::InvalidLength => "SHA-256 hex digest must be exactly 64 characters",
            Self::InvalidCharacter => "SHA-256 hex digest must use lowercase hexadecimal",
        })
    }
}

impl Error for DigestHexError {}

fn hex_value(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        _ => None,
    }
}

/// Plain SHA-256, without domain separation. This is the helper used for
/// values such as `wire_sha256`; it is intentionally not interchangeable with
/// `input_bytes_sha256`.
pub fn sha256(bytes: &[u8]) -> Sha256Digest {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    Sha256Digest(hasher.finalize().into())
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    sha256(bytes).to_hex()
}

/// SHA-256 over `domain || bytes`. The domain is exact bytes; for V1 V25
/// domains it includes the trailing NUL shown in the plan.
pub fn domain_separated_sha256(domain: &[u8], bytes: &[u8]) -> Sha256Digest {
    let mut hasher = Sha256::new();
    hasher.update(domain);
    hasher.update(bytes);
    Sha256Digest(hasher.finalize().into())
}

pub fn domain_separated_sha256_hex(domain: &[u8], bytes: &[u8]) -> String {
    domain_separated_sha256(domain, bytes).to_hex()
}

/// `SHA-256("v25.input.v1\0" || exact_wire_bytes)`.
pub fn input_bytes_sha256(exact_wire_bytes: &[u8]) -> Sha256Digest {
    domain_separated_sha256(INPUT_BYTES_V1_DOMAIN, exact_wire_bytes)
}

pub fn input_bytes_sha256_hex(exact_wire_bytes: &[u8]) -> String {
    input_bytes_sha256(exact_wire_bytes).to_hex()
}

/// `SHA-256("v25.ticket.v1\0" || canonical_json(ExecutionRecord))`.
///
/// The input must already be canonical JSON bytes for an ExecutionRecord that
/// does not contain a `ticket_digest` field.
pub fn ticket_digest(canonical_execution_record_bytes: &[u8]) -> Sha256Digest {
    domain_separated_sha256(TICKET_V1_DOMAIN, canonical_execution_record_bytes)
}

pub fn ticket_digest_hex(canonical_execution_record_bytes: &[u8]) -> String {
    ticket_digest(canonical_execution_record_bytes).to_hex()
}

/// `SHA-256("v25.outcome.v1\0" || canonical_json(OutcomeRecordV1))`.
pub fn outcome_digest(canonical_outcome_record_bytes: &[u8]) -> Sha256Digest {
    domain_separated_sha256(OUTCOME_V1_DOMAIN, canonical_outcome_record_bytes)
}

pub fn outcome_digest_hex(canonical_outcome_record_bytes: &[u8]) -> String {
    outcome_digest(canonical_outcome_record_bytes).to_hex()
}

/// `SHA-256("v25.vector.v1\0" || canonical_json(vector entry without vector_digest))`.
pub fn vector_digest(canonical_vector_entry_bytes: &[u8]) -> Sha256Digest {
    domain_separated_sha256(VECTOR_V1_DOMAIN, canonical_vector_entry_bytes)
}

pub fn vector_digest_hex(canonical_vector_entry_bytes: &[u8]) -> String {
    vector_digest(canonical_vector_entry_bytes).to_hex()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn assert_lowercase_hex64(digest: Sha256Digest) {
        let hex = digest.to_hex();
        assert_eq!(hex.len(), 64);
        assert!(hex.bytes().all(|byte| byte.is_ascii_hexdigit()));
        assert_eq!(hex, hex.to_ascii_lowercase());
    }

    #[test]
    fn digest_plain_sha256_known_vectors_and_lowercase_hex64() {
        assert_eq!(
            sha256_hex(b""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
        assert_eq!(
            sha256_hex(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        assert_lowercase_hex64(sha256(b"abc"));
    }

    #[test]
    fn digest_input_bytes_domain_matches_fixed_vector() {
        assert_eq!(
            input_bytes_sha256_hex(b""),
            "14a8b29cadfc32dbf71c145491bb2d5bacfac7020ce2491f6aee6e9b19de7afd"
        );
        assert_eq!(
            input_bytes_sha256_hex(b"abc"),
            "a120940ccc1d8359f88e306b9aa5432b8c2717a80ea7a59a253ca104e73fc269"
        );
        assert_ne!(input_bytes_sha256(b"abc"), sha256(b"abc"));
    }

    #[test]
    fn digest_ticket_and_outcome_domains_match_fixed_vectors() {
        assert_eq!(
            ticket_digest_hex(b""),
            "9c6e394417f3f6a85a6445d7822e5c46c26c9cb073159046b29a05dfd2dc4a9e"
        );
        assert_eq!(
            outcome_digest_hex(b""),
            "e0cc467f9e96b37e89e54cd2849ccd55858edf0d670f38ac4095b9c61b930bce"
        );
    }

    #[test]
    fn digest_domain_separation_is_sensitive_to_exact_domain_bytes() {
        let input = b"same-input";
        assert_ne!(
            domain_separated_sha256(b"v25.input.v1\0", input),
            domain_separated_sha256(b"v25.input.v1", input)
        );
        assert_ne!(
            domain_separated_sha256(b"v25.input.v1\0", input),
            domain_separated_sha256(b"v25.input.v1\0\0", input)
        );
        assert_ne!(
            domain_separated_sha256(b"v25.input.v1\0", input),
            domain_separated_sha256(b"v25.ticket.v1\0", input)
        );
    }

    #[test]
    fn digest_input_bytes_is_sensitive_to_exact_wire_bytes_not_json_semantics() {
        let compact = br#"{"a":1}"#;
        let padded = br#"{"a": 1}"#;
        assert_ne!(input_bytes_sha256(compact), input_bytes_sha256(padded));

        let mut one_byte_changed = compact.to_vec();
        one_byte_changed[5] = b'2';
        assert_ne!(
            input_bytes_sha256(compact),
            input_bytes_sha256(&one_byte_changed)
        );
    }

    #[test]
    fn digest_outcome_is_sensitive_to_classification_and_response_digest_bytes() {
        let ok = br#"{"manual_debt":false,"outcome":"responded_ok","residual_debt":false,"response_digest":"aa"}"#;
        let error = br#"{"manual_debt":false,"outcome":"responded_error","residual_debt":false,"response_digest":"aa"}"#;
        let different_response = br#"{"manual_debt":false,"outcome":"responded_ok","residual_debt":false,"response_digest":"ab"}"#;
        assert_ne!(outcome_digest(ok), outcome_digest(error));
        assert_ne!(outcome_digest(ok), outcome_digest(different_response));
    }

    #[test]
    fn digest_hex_parser_accepts_only_lowercase_hex64() {
        let digest = sha256(b"abc");
        let hex = digest.to_hex();
        assert_eq!(Sha256Digest::from_hex(&hex).unwrap(), digest);
        assert_eq!(hex.parse::<Sha256Digest>().unwrap(), digest);

        assert_eq!(
            Sha256Digest::from_hex(&hex[..63]),
            Err(DigestHexError::InvalidLength)
        );
        assert_eq!(
            Sha256Digest::from_hex(&hex.to_ascii_uppercase()),
            Err(DigestHexError::InvalidCharacter)
        );
        assert_eq!(
            Sha256Digest::from_hex(&format!("{}x", &hex[..63])),
            Err(DigestHexError::InvalidCharacter)
        );
    }
}
