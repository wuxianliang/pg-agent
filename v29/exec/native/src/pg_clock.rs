//! Conservative action-edge clock arithmetic for the owner execute path.
//!
//! # Clock domains
//!
//! This module mixes exactly two clock domains.  The distinction is part of the
//! contract, not an implementation detail:
//!
//! - **DB wall-clock millisecond domain**: `db_sample_upper_ms`, `authorization_expiry_ms`,
//!   and `lease_until_ms` are millisecond readings/deadlines of the trusted database wall
//!   clock, and `action_deadline_ms`/`cleanup_margin_ms` are wall-clock policy durations
//!   in that same domain.  They are inputs produced by the v29 fabric, not owner-monotonic
//!   measurements, so they enter the bound directly and receive no rate correction.
//! - **Owner-monotonic measurement domain**: `rtt_micros` and
//!   `post_finish_elapsed_micros` are the only owner-local monotonic measurements.  They
//!   enter the bound exclusively through `sample_age_upper_ms`, and the rate correction
//!   applies to that measured sample age alone.
//!
//! # Explicit premises of the private trusted-clock contract
//!
//! The following are *stipulated premises* of the private trusted-clock contract between
//! the owner entrypoint and its controlled database.  They are not measurements, not
//! empirical claims, and not verified by this module; deployments that cannot honor them
//! are outside the contract:
//!
//! - `db_sample_upper_ms` is a millisecond ceiling of the trusted database wall clock
//!   sampled somewhere inside the measured clock-sample round trip.
//! - The owner monotonic clock and the database wall clock differ in rate by at most
//!   `MAX_CLOCK_RATE_ERROR_PPM` over the bounded sample age.  The correction below uses
//!   the exact slow-monotonic reciprocal bound `age * error / (1 - error)`, rounded up;
//!   a fast monotonic measurement is already conservative.
//! - The database wall clock performs no forward step inside the bounded horizon that
//!   starts at the sample and ends when the action plus cleanup must complete.  A
//!   backward step is fail-safe for an upper bound because it moves the database clock
//!   away from expiry/lease exhaustion.
//! - Lease provenance remains a trusted input to this private entrypoint.
//!
//! # Non-claims
//!
//! This module does not independently authenticate or prove lease provenance, and it
//! claims nothing about universal clock agreement: the bound is a private contract
//! between this owner entrypoint and its controlled database clock, valid only while
//! the premises above hold.

/// Upper bound on the relative rate error between the database wall clock and the
/// owner-local monotonic clock, in parts per million.  1000 ppm is 0.1%.  This is a
/// contract premise (see the module documentation), not a measured quantity.
pub const MAX_CLOCK_RATE_ERROR_PPM: u64 = 1_000;

/// Maximum rate-adjusted total age of a trusted clock sample at the action edge, in
/// milliseconds.  The limit is a wall-clock-domain quantity, so the monotonic-measured
/// sample age is corrected by the rate margin before comparison.
pub const CLOCK_SAMPLE_FRESHNESS_LIMIT_MS: u64 = 1_000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ActionEdgeClockInput {
    pub db_sample_upper_ms: u64,
    pub rtt_micros: u128,
    pub post_finish_elapsed_micros: u128,
    pub action_deadline_ms: u64,
    pub cleanup_margin_ms: u64,
    pub authorization_expiry_ms: u64,
    pub lease_until_ms: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ActionEdgeClockDecision {
    pub rtt_upper_ms: u64,
    pub post_finish_elapsed_upper_ms: u64,
    pub sample_age_upper_ms: u64,
    pub rate_margin_ms: u64,
    pub rate_adjusted_age_ms: u64,
    pub conservative_now_ms: u64,
    pub action_complete_ms: u64,
    pub required_lease_ms: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ClockBoundError {
    IntervalOverflow,
    StaleClockSample,
    AuthorizationExpired,
    InsufficientLease,
}

fn ceil_microseconds_to_ms(micros: u128) -> Result<u64, ClockBoundError> {
    let milliseconds = micros / 1_000 + u128::from(micros % 1_000 != 0);
    u64::try_from(milliseconds).map_err(|_| ClockBoundError::IntervalOverflow)
}

fn ceil_div_to_u64(numerator: u128, denominator: u128) -> Result<u64, ClockBoundError> {
    if denominator == 0 {
        return Err(ClockBoundError::IntervalOverflow);
    }
    let quotient = numerator / denominator + u128::from(numerator % denominator != 0);
    u64::try_from(quotient).map_err(|_| ClockBoundError::IntervalOverflow)
}

fn rate_margin_ms(sample_age_upper_ms: u64) -> Result<u64, ClockBoundError> {
    let ppm = u128::from(MAX_CLOCK_RATE_ERROR_PPM);
    if ppm >= 1_000_000 {
        return Err(ClockBoundError::IntervalOverflow);
    }
    let numerator = u128::from(sample_age_upper_ms)
        .checked_mul(ppm)
        .ok_or(ClockBoundError::IntervalOverflow)?;
    ceil_div_to_u64(numerator, 1_000_000 - ppm)
}

/// Evaluate the conservative clock predicates at the action edge.
///
/// `sample_age_upper_ms` is `ceil(rtt) + ceil(post_finish_elapsed)`.  Freshness compares
/// the rate-adjusted total age `sample_age_upper_ms + rate_margin_ms` against the limit:
/// the limit is a wall-clock-domain quantity while the age is monotonic-measured, so an
/// unadjusted comparison would mix the two domains.  `conservative_now_ms` is
/// `db_sample_upper + sample_age_upper + rate_margin`; every addition, subtraction,
/// multiplication, and conversion is checked and any overflow fails closed.
pub fn evaluate_action_edge_clock(
    input: ActionEdgeClockInput,
) -> Result<ActionEdgeClockDecision, ClockBoundError> {
    let rtt_upper_ms = ceil_microseconds_to_ms(input.rtt_micros)?;
    let post_finish_elapsed_upper_ms = ceil_microseconds_to_ms(input.post_finish_elapsed_micros)?;
    let sample_age_upper_ms = rtt_upper_ms
        .checked_add(post_finish_elapsed_upper_ms)
        .ok_or(ClockBoundError::IntervalOverflow)?;
    let rate_margin_ms = rate_margin_ms(sample_age_upper_ms)?;
    let rate_adjusted_age_ms = sample_age_upper_ms
        .checked_add(rate_margin_ms)
        .ok_or(ClockBoundError::IntervalOverflow)?;
    if rate_adjusted_age_ms > CLOCK_SAMPLE_FRESHNESS_LIMIT_MS {
        return Err(ClockBoundError::StaleClockSample);
    }
    let conservative_now_ms = input.db_sample_upper_ms
        .checked_add(sample_age_upper_ms)
        .and_then(|value| value.checked_add(rate_margin_ms))
        .ok_or(ClockBoundError::IntervalOverflow)?;
    let action_complete_ms = conservative_now_ms
        .checked_add(input.action_deadline_ms)
        .ok_or(ClockBoundError::IntervalOverflow)?;
    if action_complete_ms > input.authorization_expiry_ms {
        return Err(ClockBoundError::AuthorizationExpired);
    }
    let required_lease_ms = input.action_deadline_ms
        .checked_add(input.cleanup_margin_ms)
        .ok_or(ClockBoundError::IntervalOverflow)?;
    let remaining_lease_ms = input.lease_until_ms
        .checked_sub(conservative_now_ms)
        .ok_or(ClockBoundError::InsufficientLease)?;
    if remaining_lease_ms < required_lease_ms {
        return Err(ClockBoundError::InsufficientLease);
    }

    Ok(ActionEdgeClockDecision {
        rtt_upper_ms,
        post_finish_elapsed_upper_ms,
        sample_age_upper_ms,
        rate_margin_ms,
        rate_adjusted_age_ms,
        conservative_now_ms,
        action_complete_ms,
        required_lease_ms,
    })
}
