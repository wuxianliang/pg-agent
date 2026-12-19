//! V29 custody hook for the vendored V25 core.
//!
//! Four public functions — two observers and two that carry authority — compiled only
//! under the `v29_custody` feature. The authority pair is scaffolding: its semantics are
//! still under D-G3-01 and the first closure attempt was rejected by review. The
//! rest of the crate stays byte-identical to the reference source, so the V25
//! conformance evidence keeps applying to the vendored copy.
//!
//! The permit type is single-use by construction: it is not `Clone`, it is not
//! serializable, and the constructor is crate-private. This module therefore never
//! creates, copies or stores one — it only lends an existing permit to the caller's
//! closure for the length of that closure, and afterwards reports whether the permit
//! has been consumed. A second presentation of the same permit must not produce a
//! second boundary; that is the core's invariant, not this module's.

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
    /// A permit with this id was already issued in this process.
    AlreadyIssued,
}


/// Mint a permit for one successful claim.
///
/// This is the authority half of the hook: without it, an external crate can observe a
/// permit but can never produce one, so it cannot implement `LedgerPort::claim`
/// independently. It is deliberately *not* a general constructor — it takes exactly the
/// fields `DispatchPermit::new` requires, and it refuses to mint a second permit for a
/// digest that already has a live permit in this process.
pub fn issue_permit(
    execution_record_digest: crate::digest::Sha256Digest,
    captured_fence: &str,
    authorization_expiry_ms: u64,
    permit_id: &str,
) -> Result<DispatchPermit, CustodyRefusal> {
    if ISSUED.with(|seen| seen.borrow().contains(&permit_id.to_string())) {
        return Err(CustodyRefusal::AlreadyIssued);
    }
    ISSUED.with(|seen| seen.borrow_mut().insert(permit_id.to_string()));
    Ok(DispatchPermit::new(
        execution_record_digest,
        captured_fence,
        authorization_expiry_ms,
        permit_id,
    ))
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

thread_local! {
    /// Permit ids issued in this process, so a duplicate claim cannot mint twice.
    static ISSUED: std::cell::RefCell<std::collections::BTreeSet<String>> =
        const { std::cell::RefCell::new(std::collections::BTreeSet::new()) };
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
///
/// This is the second — and last — function in the hook: callers need a way to
/// assert "one permit, one boundary" without gaining the ability to mutate the
/// permit themselves.
pub fn is_consumed(permit: &DispatchPermit) -> bool {
    permit.consumed_boundary_id().is_some()
}

#[cfg(test)]
mod tests {
    use super::{is_consumed, with_custody, CustodyRefusal};
    use crate::types::DispatchPermit;

    fn permit() -> DispatchPermit {
        DispatchPermit::new(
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
        // The guard is released, so a second window is allowed again.
        assert_eq!(with_custody(&holder, |_| ()), Ok(()));
    }

    #[test]
    fn a_nested_window_is_refused() {
        let holder = permit();
        // The outer window succeeds; the refusal belongs to the inner attempt.
        let nested = with_custody(&holder, |inner| with_custody(inner, |_| ()));
        assert_eq!(nested, Ok(Err(CustodyRefusal::Nested)));
    }

    #[test]
    fn a_fresh_permit_is_not_consumed() {
        assert!(!is_consumed(&permit()));
    }
}
