//! V29 custody hook for the vendored V25 core.
//!
//! Four public functions — two observers and two that carry authority — compiled only
//! under the `v29_custody` feature.  The rest of the crate stays byte-identical to the
//! reference source, so the V25 conformance evidence keeps applying to the vendored copy.
//!
//! The permit type is single-use by construction: it is not `Clone`, it is not
//! serializable, and the constructor is crate-private.  This module is only the declared
//! forwarding hook for that constructor/mutator.  It is **not** a ledger, a uniqueness
//! authority, or a deduplication mechanism: PostgreSQL decides whether a claim is the
//! acknowledged winner.  The only process-local guard retained here is the nesting
//! guard, which exists to stop a custody window from containing another one.

use crate::types::DispatchPermit;
use std::cell::Cell;

thread_local! {
    /// Guards against nesting: a custody window cannot contain another one.
    static IN_CUSTODY: Cell<bool> = const { Cell::new(false) };
}

/// Why a custody window was refused.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CustodyRefusal {
    /// A custody window is already open on this thread.
    Nested,
    /// The permit was already consumed before the window opened.
    AlreadyConsumed,
}

/// Mint a permit for one successful claim.
///
/// The caller must already know that the durable claim won and committed.  This hook
/// performs no deduplication and stores no durable or process-wide claim state.
pub fn issue_permit(
    execution_record_digest: crate::digest::Sha256Digest,
    captured_fence: &str,
    authorization_expiry_ms: u64,
    permit_id: &str,
) -> DispatchPermit {
    DispatchPermit::new(
        execution_record_digest,
        captured_fence,
        authorization_expiry_ms,
        permit_id,
    )
}

/// Consume a permit and return the boundary it was bound to.
///
/// A second consumption returns the *original* boundary id without mutating anything,
/// which is what makes a repeated in-process presentation a replay rather than a second
/// boundary. `None` means the permit had never been consumed.
pub fn consume_permit(permit: &mut DispatchPermit, boundary_id: &str) -> Option<String> {
    if let Some(existing) = permit.consumed_boundary_id() {
        return Some(existing.to_string());
    }
    permit.mark_consumed(boundary_id);
    None
}

/// Run `body` while holding the permit for custody.
///
/// Returns `Err(CustodyRefusal)` without calling `body` when the permit has already
/// been consumed or when a window is already open on this thread.
pub fn with_custody<T>(
    permit: &DispatchPermit,
    body: impl FnOnce(&DispatchPermit) -> T,
) -> Result<T, CustodyRefusal> {
    if permit.consumed_boundary_id().is_some() {
        return Err(CustodyRefusal::AlreadyConsumed);
    }
    if IN_CUSTODY.with(Cell::get) {
        return Err(CustodyRefusal::Nested);
    }
    IN_CUSTODY.with(|flag| flag.set(true));
    let outcome = body(permit);
    IN_CUSTODY.with(|flag| flag.set(false));
    Ok(outcome)
}

/// Whether the permit has been consumed, as observed through the public accessor.
pub fn is_consumed(permit: &DispatchPermit) -> bool {
    permit.consumed_boundary_id().is_some()
}

#[cfg(test)]
mod tests {
    use super::{consume_permit, is_consumed, issue_permit, with_custody, CustodyRefusal};
    use crate::types::DispatchPermit;

    fn permit() -> DispatchPermit {
        issue_permit(
            crate::digest::Sha256Digest::from_bytes([7u8; 32]),
            "fence-test",
            1_000,
            "permit-test",
        )
    }

    #[test]
    fn a_window_lends_the_permit_and_releases_the_guard() {
        let holder = permit();
        let lent = with_custody(&holder, |inner| inner.permit_id().to_string());
        assert_eq!(lent, Ok("permit-test".to_string()));
        assert_eq!(with_custody(&holder, |_| ()), Ok(()));
    }

    #[test]
    fn a_nested_window_is_refused() {
        let holder = permit();
        let nested = with_custody(&holder, |inner| with_custody(inner, |_| ()));
        assert_eq!(nested, Ok(Err(CustodyRefusal::Nested)));
    }

    #[test]
    fn consumption_is_single_use_and_replays_the_original_boundary() {
        let mut holder = permit();
        assert!(!is_consumed(&holder));
        assert_eq!(consume_permit(&mut holder, "boundary-one"), None);
        assert!(is_consumed(&holder));
        assert_eq!(
            consume_permit(&mut holder, "boundary-two"),
            Some("boundary-one".to_string())
        );
    }
}
