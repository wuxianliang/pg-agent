//! Bounded reentry guards for same-root nested child frames.
//!
//! These checks run on Rust's stack before a child Store is created. A child
//! never shares a Store with its parent, never inherits a raw host pointer and
//! never reenters beyond the frozen profile-v2 depth/call/fuel envelope.

pub const PROFILE_MAX_CHILD_DEPTH: usize = 2;
pub const PROFILE_MAX_CHILD_CALLS: u32 = 4;
pub const MAX_CHILD_FUEL_SLICE: u64 = 20_000_000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ChildFrameMeta {
    pub generation: u64,
    pub fuel_slice: u64,
    pub parent_ticket: u64,
    pub handle: u64,
}

pub fn validate_child_reentry(
    current_depth: usize,
    started_calls: u32,
    generation: u64,
    fuel_slice: u64,
) -> Result<(), &'static str> {
    if current_depth == 0 || current_depth + 1 > PROFILE_MAX_CHILD_DEPTH {
        return Err("child_depth_limit");
    }
    if started_calls >= PROFILE_MAX_CHILD_CALLS {
        return Err("child_call_limit");
    }
    if generation == 0 || fuel_slice == 0 || fuel_slice > MAX_CHILD_FUEL_SLICE {
        return Err("child_binding_invalid");
    }
    Ok(())
}

/// Exact refund invariant used by `v29_async_poll` when a child frame retires.
/// tag 0 refunds `slice - spent` (unused reservation); tag 1/2 refund zero.
pub fn child_refund_for_outcome(tag: u8, slice: u64, spent: u64) -> Result<u64, &'static str> {
    if slice == 0 || slice > MAX_CHILD_FUEL_SLICE {
        return Err("child_slice_invalid");
    }
    match tag {
        0 => Ok(slice.saturating_sub(spent)),
        1 | 2 => Ok(0),
        _ => Err("child_envelope_tag_invalid"),
    }
}

/// Verify the retiring child frame binding matches the parent wake slot.
pub fn validate_child_return_binding(
    meta: &ChildFrameMeta,
    pending_child_handle: u64,
    expected_parent_ticket: u64,
) -> Result<(), &'static str> {
    if pending_child_handle == 0 || meta.handle != pending_child_handle {
        return Err("child_handle_mismatch");
    }
    if meta.parent_ticket != expected_parent_ticket || meta.parent_ticket == 0 {
        return Err("child_parent_ticket_mismatch");
    }
    if meta.generation == 0 {
        return Err("child_generation_invalid");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn enforces_depth_generation_and_call_limits() {
        assert_eq!(validate_child_reentry(1, 0, 1, 10), Ok(()));
        assert_eq!(validate_child_reentry(0, 0, 1, 10), Err("child_depth_limit"));
        assert_eq!(validate_child_reentry(2, 0, 1, 10), Err("child_depth_limit"));
        assert_eq!(validate_child_reentry(1, PROFILE_MAX_CHILD_CALLS, 1, 10), Err("child_call_limit"));
        assert_eq!(validate_child_reentry(1, 0, 0, 10), Err("child_binding_invalid"));
        assert_eq!(validate_child_reentry(1, 0, 1, 0), Err("child_binding_invalid"));
        assert_eq!(
            validate_child_reentry(1, 0, 1, MAX_CHILD_FUEL_SLICE + 1),
            Err("child_binding_invalid"),
            "slice above 20M cap refused"
        );
    }

    #[test]
    fn refund_math_matches_exact_charge_once_invariant() {
        // Parent pays R - S before child and receives refund back on success:
        // total deduction on success = S - refund = spent (partial slice case 12M slice, 2M used).
        let slice = 12_000_000;
        let spent = 2_000_000;
        let refund = child_refund_for_outcome(0, slice, spent).unwrap();
        assert_eq!(slice - refund, spent);
        assert_eq!(child_refund_for_outcome(1, slice, spent), Ok(0));
        assert_eq!(child_refund_for_outcome(2, slice, spent), Ok(0));
        assert_eq!(child_refund_for_outcome(3, slice, spent), Err("child_envelope_tag_invalid"));
        assert_eq!(child_refund_for_outcome(0, 0, 0), Err("child_slice_invalid"));
    }

    #[test]
    fn return_binding_binds_real_handle_and_parent_ticket_once() {
        let meta = ChildFrameMeta { generation: 3, fuel_slice: 100, parent_ticket: 9, handle: 7 };
        assert_eq!(validate_child_return_binding(&meta, 7, 9), Ok(()));
        assert_eq!(validate_child_return_binding(&meta, 8, 9), Err("child_handle_mismatch"));
        assert_eq!(validate_child_return_binding(&meta, 7, 10), Err("child_parent_ticket_mismatch"));
        assert_eq!(validate_child_return_binding(&meta, 0, 9), Err("child_handle_mismatch"));
        let zero_gen = ChildFrameMeta { generation: 0, ..meta };
        assert_eq!(validate_child_return_binding(&zero_gen, 7, 9), Err("child_generation_invalid"));
    }
}
