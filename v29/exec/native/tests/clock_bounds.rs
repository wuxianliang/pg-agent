//! Deterministic action-edge clock arithmetic evidence.
//!
//! These lanes use integer microsecond inputs only.  They do not sleep or otherwise
//! depend on a real clock to prove rounding, equality, first-rejected-millisecond,
//! freshness, or overflow behavior.
//!
//! Domain premise exercised throughout: `db_sample_upper_ms`, `authorization_expiry_ms`,
//! `lease_until_ms`, `action_deadline_ms`, and `cleanup_margin_ms` are DB wall-clock
//! millisecond domain inputs (wall-clock readings or wall-clock policy durations), while
//! `rtt_micros`/`post_finish_elapsed_micros` are the only owner-monotonic measurements.
//! The rate correction therefore applies to the measured sample age alone, never to the
//! wall-clock deadline/cleanup horizon.

use v29_exec_native::pg_clock::{
    evaluate_action_edge_clock, ActionEdgeClockInput, ClockBoundError,
};

fn input(
    db_sample_upper_ms: u64,
    rtt_micros: u128,
    post_finish_elapsed_micros: u128,
    action_deadline_ms: u64,
    cleanup_margin_ms: u64,
    authorization_expiry_ms: u64,
    lease_until_ms: u64,
) -> ActionEdgeClockInput {
    ActionEdgeClockInput {
        db_sample_upper_ms,
        rtt_micros,
        post_finish_elapsed_micros,
        action_deadline_ms,
        cleanup_margin_ms,
        authorization_expiry_ms,
        lease_until_ms,
    }
}

#[test]
fn fractional_microsecond_inputs_round_up() {
    let decision = evaluate_action_edge_clock(input(10_000, 1, 1_001, 50, 20, 10_054, 10_074))
        .expect("fractional boundary input is valid");
    assert_eq!(decision.rtt_upper_ms, 1);
    assert_eq!(decision.post_finish_elapsed_upper_ms, 2);
    assert_eq!(decision.sample_age_upper_ms, 3);
    assert_eq!(decision.rate_margin_ms, 1);
    assert_eq!(decision.rate_adjusted_age_ms, 4);
    assert_eq!(decision.conservative_now_ms, 10_004);
    assert_eq!(decision.action_complete_ms, 10_054);
    assert_eq!(decision.required_lease_ms, 70);
}

#[test]
fn bound_includes_rtt() {
    let decision = evaluate_action_edge_clock(input(1_000, 250_000, 0, 0, 0, 1_251, 1_251))
        .expect("exact RTT boundary input is valid");
    assert_eq!(decision.rtt_upper_ms, 250);
    assert_eq!(decision.sample_age_upper_ms, 250);
    assert_eq!(decision.rate_margin_ms, 1);
    assert_eq!(decision.conservative_now_ms, 1_251);
}

#[test]
fn bound_includes_post_finish_elapsed() {
    let decision = evaluate_action_edge_clock(input(1_000, 0, 250_000, 0, 0, 1_251, 1_251))
        .expect("exact elapsed boundary input is valid");
    assert_eq!(decision.post_finish_elapsed_upper_ms, 250);
    assert_eq!(decision.sample_age_upper_ms, 250);
    assert_eq!(decision.rate_margin_ms, 1);
    assert_eq!(decision.conservative_now_ms, 1_251);
}

#[test]
fn bound_includes_rate_margin() {
    let decision = evaluate_action_edge_clock(input(2_000, 999_000, 0, 0, 0, 3_000, 3_000))
        .expect("rate-margin boundary input is valid");
    assert_eq!(decision.sample_age_upper_ms, 999);
    assert_eq!(decision.rate_margin_ms, 1);
    assert_eq!(decision.conservative_now_ms, 3_000);
}

#[test]
fn freshness_uses_rate_adjusted_total_age_boundary() {
    // The freshness limit is wall-clock-domain, so the monotonic-measured age is compared
    // only after the rate correction: age 999 ms plus its 1 ms margin lands exactly on the
    // 1000 ms limit and remains fresh, while age 1000 ms plus its 2 ms margin is the first
    // rejected input.
    let exact = evaluate_action_edge_clock(input(0, 999_000, 0, 0, 0, 1_000, 1_000))
        .expect("rate-adjusted total age exactly 1000 ms remains fresh");
    assert_eq!(exact.sample_age_upper_ms, 999);
    assert_eq!(exact.rate_margin_ms, 1);
    assert_eq!(exact.rate_adjusted_age_ms, 1_000);
    assert_eq!(exact.conservative_now_ms, 1_000);

    let first_rejected = evaluate_action_edge_clock(input(0, 999_000, 1_000, 0, 0, 2_000, 2_000));
    assert_eq!(first_rejected, Err(ClockBoundError::StaleClockSample));

    // The round-trip portion is part of the total age: with identical post-finish elapsed
    // time, the larger RTT alone decides freshness.
    let small_rtt = evaluate_action_edge_clock(input(0, 998_000, 1_000, 0, 0, 1_000, 1_000))
        .expect("998 ms RTT plus 1 ms post-finish age stays fresh at the exact boundary");
    assert_eq!(small_rtt.sample_age_upper_ms, 999);
    assert_eq!(small_rtt.rate_adjusted_age_ms, 1_000);
    let larger_rtt = evaluate_action_edge_clock(input(0, 999_000, 1_000, 0, 0, 2_000, 2_000));
    assert_eq!(larger_rtt, Err(ClockBoundError::StaleClockSample));
}

#[test]
fn expiry_accepts_equality_rejects_first_overdue_ms() {
    let equality = evaluate_action_edge_clock(input(5_000, 100_000, 100_000, 10, 0, 5_211, 5_211))
        .expect("action completion exactly at expiry is authorized");
    assert_eq!(equality.conservative_now_ms, 5_201);
    assert_eq!(equality.action_complete_ms, 5_211);

    let first_overdue = evaluate_action_edge_clock(
        input(5_000, 100_000, 100_000, 10, 0, 5_210, 5_211)
    );
    assert_eq!(first_overdue, Err(ClockBoundError::AuthorizationExpired));
}

#[test]
fn lease_accepts_exact_requirement_rejects_one_ms_short() {
    let exact = evaluate_action_edge_clock(input(5_000, 100_000, 100_000, 10, 5, 5_211, 5_216))
        .expect("lease exactly covering action plus cleanup is sufficient");
    assert_eq!(exact.conservative_now_ms, 5_201);
    assert_eq!(exact.required_lease_ms, 15);

    let one_short = evaluate_action_edge_clock(
        input(5_000, 100_000, 100_000, 10, 5, 5_211, 5_215)
    );
    assert_eq!(one_short, Err(ClockBoundError::InsufficientLease));
}

#[test]
fn wall_clock_domain_inputs_enter_unadjusted() {
    // `action_deadline_ms`/`cleanup_margin_ms` are wall-clock policy durations, not
    // monotonic measurements: they must enter the horizon exactly, with no rate correction,
    // even though the sample age itself is corrected.
    let decision = evaluate_action_edge_clock(input(10_000, 500_000, 400_000, 300, 700, 11_201, 12_101))
        .expect("wall-domain horizon input is valid");
    assert_eq!(decision.sample_age_upper_ms, 900);
    assert_eq!(decision.rate_margin_ms, 1);
    assert_eq!(decision.conservative_now_ms, 10_901);
    assert_eq!(decision.action_complete_ms - decision.conservative_now_ms, 300);
    assert_eq!(decision.action_complete_ms, 11_201);
    assert_eq!(decision.required_lease_ms, 1_000);
}

#[test]
fn overflow_and_saturating_inputs_fail_closed() {
    // Lease entirely in the past with a zero requirement is still insufficient: a
    // saturating subtraction would report zero remaining lease and wrongly pass.
    let lease_in_past_zero_requirement = evaluate_action_edge_clock(input(1_000, 0, 0, 0, 0, 1_000, 999));
    assert_eq!(lease_in_past_zero_requirement, Err(ClockBoundError::InsufficientLease));

    // db_sample_upper + sample_age overflows u64.
    let db_overflow = evaluate_action_edge_clock(input(u64::MAX, 1_000, 0, 0, 0, u64::MAX, u64::MAX));
    assert_eq!(db_overflow, Err(ClockBoundError::IntervalOverflow));

    // conservative_now + action_deadline overflows u64.
    let deadline_overflow = evaluate_action_edge_clock(input(1_000, 0, 0, u64::MAX, 0, u64::MAX, u64::MAX));
    assert_eq!(deadline_overflow, Err(ClockBoundError::IntervalOverflow));

    // Microsecond-to-millisecond conversion exceeds u64.
    let duration_overflow = evaluate_action_edge_clock(input(1_000, u128::MAX, 0, 0, 0, u64::MAX, u64::MAX));
    assert_eq!(duration_overflow, Err(ClockBoundError::IntervalOverflow));

    // ceil(rtt) + ceil(post_finish_elapsed) itself overflows u64 even though each
    // conversion individually fits: rtt_micros converts to exactly u64::MAX ms.
    let sample_age_overflow = evaluate_action_edge_clock(
        input(1_000, u128::from(u64::MAX) * 1_000, 1_000, 0, 0, u64::MAX, u64::MAX)
    );
    assert_eq!(sample_age_overflow, Err(ClockBoundError::IntervalOverflow));

    // sample_age + rate_margin overflows u64: the sample age converts exactly to
    // u64::MAX ms with zero post-finish elapsed, so the addition is reached and overflows.
    let adjusted_age_overflow = evaluate_action_edge_clock(
        input(1_000, u128::from(u64::MAX) * 1_000, 0, 0, 0, u64::MAX, u64::MAX)
    );
    assert_eq!(adjusted_age_overflow, Err(ClockBoundError::IntervalOverflow));

    // action_deadline + cleanup_margin overflows u64 while the completion-time addition
    // does not: conservative_now is zero here, so u64::MAX reaches the lease arithmetic.
    let required_lease_overflow = evaluate_action_edge_clock(
        input(0, 0, 0, u64::MAX, 1, u64::MAX, u64::MAX)
    );
    assert_eq!(required_lease_overflow, Err(ClockBoundError::IntervalOverflow));
}
