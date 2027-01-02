//! Bounded, versioned business continuation material for G9-2 frames.
//!
//! Only opaque business context bytes and an explicit target tag are encoded.
//! No stack image, Store handle, pointer or PostgreSQL state is serialized, and
//! external targets never become dispatchable before wave 5: they return the
//! frozen `external_target_requires_commit` refusal.

pub const CONTINUATION_VERSION: u8 = 1;
pub const MAX_BUSINESS_CONTEXT: usize = 4096;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ContinuationTarget {
    LocalChild,
    ExternalTarget,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ContinuationMaterial {
    pub sequence: u32,
    pub business_context: Vec<u8>,
}

pub fn build_continuation(
    target: ContinuationTarget,
    sequence: u32,
    business_context: &[u8],
) -> Result<Vec<u8>, &'static str> {
    if target == ContinuationTarget::ExternalTarget {
        return Err("external_target_requires_commit");
    }
    if business_context.len() > MAX_BUSINESS_CONTEXT {
        return Err("continuation_context_limit");
    }
    // Header layout: version(1) || sequence_be(4) || len_be(4) || bytes.
    let mut out = Vec::with_capacity(9 + business_context.len());
    out.push(CONTINUATION_VERSION);
    out.extend_from_slice(&sequence.to_be_bytes());
    out.extend_from_slice(&(business_context.len() as u32).to_be_bytes());
    out.extend_from_slice(business_context);
    Ok(out)
}

pub fn parse_continuation(bytes: &[u8]) -> Result<(u32, Vec<u8>), &'static str> {
    if bytes.is_empty() || bytes.len() < 9 {
        return Err("continuation_truncated");
    }
    if bytes[0] != CONTINUATION_VERSION {
        return Err("continuation_version_refused");
    }
    let sequence = u32::from_be_bytes(bytes[1..5].try_into().map_err(|_| "continuation_truncated")?);
    let len = u32::from_be_bytes(bytes[5..9].try_into().map_err(|_| "continuation_truncated")?) as usize;
    if len > MAX_BUSINESS_CONTEXT || bytes.len() != 9 + len {
        return Err("continuation_length_mismatch");
    }
    Ok((sequence, bytes[9..].to_vec()))
}

#[cfg(test)]
mod tests {
    use super::{build_continuation, parse_continuation, ContinuationTarget, CONTINUATION_VERSION, MAX_BUSINESS_CONTEXT};

    #[test]
    fn local_continuation_roundtrip_is_exact_and_versioned() {
        let body = build_continuation(ContinuationTarget::LocalChild, 7, b"biz-key-1").expect("build");
        assert_eq!(body[0], CONTINUATION_VERSION);
        let (seq, ctx) = parse_continuation(&body).expect("parse");
        assert_eq!(seq, 7);
        assert_eq!(ctx, b"biz-key-1");
    }

    #[test]
    fn external_target_is_refused_before_wave_five() {
        assert_eq!(
            build_continuation(ContinuationTarget::ExternalTarget, 1, b"x"),
            Err("external_target_requires_commit")
        );
    }

    #[test]
    fn oversize_truncated_and_trailing_bytes_are_refused() {
        assert_eq!(
            build_continuation(ContinuationTarget::LocalChild, 1, &vec![0u8; MAX_BUSINESS_CONTEXT + 1]),
            Err("continuation_context_limit")
        );
        let good = build_continuation(ContinuationTarget::LocalChild, 2, b"abcd").expect("build");
        assert_eq!(parse_continuation(&good[..8]), Err("continuation_truncated"));
        let mut bad = good.clone();
        bad[0] = 2;
        assert_eq!(parse_continuation(&bad), Err("continuation_version_refused"));
        let mut extra = good.clone();
        extra.push(0);
        assert_eq!(parse_continuation(&extra), Err("continuation_length_mismatch"));
    }
}
