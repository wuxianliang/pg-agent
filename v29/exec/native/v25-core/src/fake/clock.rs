//! Controllable fake implementation of the conservative Clock port.

use crate::ports::{Clock, ClockError};
use crate::types::{LeaseObservation, LedgerTimeSample};

pub fn conservative_now_ms(
    monotonic_now_ms: u64,
    sample: &LedgerTimeSample,
) -> Result<u64, ClockError> {
    if monotonic_now_ms < sample.captured_at_mono_ms {
        return Err(ClockError::ClockRewind);
    }
    if monotonic_now_ms > sample.valid_until_mono_ms {
        return Err(ClockError::StaleSample);
    }
    let rtt = sample
        .rtt_upper_bound_ms
        .ok_or(ClockError::MissingRttUpperBound)?;
    let elapsed = monotonic_now_ms - sample.captured_at_mono_ms;
    let elapsed_plus_rtt = elapsed
        .checked_add(rtt)
        .ok_or(ClockError::InvalidInterval)?;
    sample
        .ledger_time_upper_bound_ms
        .checked_add(elapsed_plus_rtt)
        .ok_or(ClockError::InvalidInterval)
}

#[derive(Clone, Debug)]
pub struct FakeClock {
    monotonic_now_ms: u64,
    ledger_time_upper_bound_ms: Option<u64>,
    rtt_upper_bound_ms: Option<u64>,
    sample_freshness_ms: u64,
}

impl FakeClock {
    pub fn new(
        monotonic_now_ms: u64,
        ledger_time_upper_bound_ms: u64,
        rtt_upper_bound_ms: Option<u64>,
        sample_freshness_ms: u64,
    ) -> Self {
        Self {
            monotonic_now_ms,
            ledger_time_upper_bound_ms: Some(ledger_time_upper_bound_ms),
            rtt_upper_bound_ms,
            sample_freshness_ms,
        }
    }

    pub fn without_ledger_sample(monotonic_now_ms: u64) -> Self {
        Self {
            monotonic_now_ms,
            ledger_time_upper_bound_ms: None,
            rtt_upper_bound_ms: Some(0),
            sample_freshness_ms: 0,
        }
    }

    pub fn advance_ms(&mut self, delta_ms: u64) {
        self.monotonic_now_ms = self.monotonic_now_ms.saturating_add(delta_ms);
        if let Some(upper) = &mut self.ledger_time_upper_bound_ms {
            *upper = upper.saturating_add(delta_ms);
        }
    }

    pub fn rewind_monotonic_ms(&mut self, delta_ms: u64) {
        self.monotonic_now_ms = self.monotonic_now_ms.saturating_sub(delta_ms);
    }

    pub fn set_rtt_upper_bound_ms(&mut self, rtt: Option<u64>) {
        self.rtt_upper_bound_ms = rtt;
    }

    pub fn set_ledger_time_upper_bound_ms(&mut self, upper: Option<u64>) {
        self.ledger_time_upper_bound_ms = upper;
    }

    pub fn ledger_time_upper_bound_ms(&self) -> Option<u64> {
        self.ledger_time_upper_bound_ms
    }
}

impl Clock for FakeClock {
    fn monotonic_now_ms(&self) -> u64 {
        self.monotonic_now_ms
    }

    fn capture_lease_observation(
        &mut self,
        lease_until_ms: u64,
    ) -> Result<LeaseObservation, ClockError> {
        let ledger_time_upper_bound_ms = self
            .ledger_time_upper_bound_ms
            .ok_or(ClockError::InvalidInterval)?;
        Ok(LeaseObservation {
            lease_until_ms,
            sample: LedgerTimeSample {
                ledger_time_upper_bound_ms,
                captured_at_mono_ms: self.monotonic_now_ms,
                rtt_upper_bound_ms: self.rtt_upper_bound_ms,
                valid_until_mono_ms: self
                    .monotonic_now_ms
                    .saturating_add(self.sample_freshness_ms),
            },
        })
    }

    fn remaining_lease_ms(
        &self,
        observation: &LeaseObservation,
        required_ms: u64,
    ) -> Result<u64, ClockError> {
        let conservative_now = conservative_now_ms(self.monotonic_now_ms, &observation.sample)?;
        let remaining = observation.lease_until_ms.saturating_sub(conservative_now);
        if remaining < required_ms {
            Err(ClockError::InsufficientLease)
        } else {
            Ok(remaining)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fake_clock_remaining_lease_deducts_upper_elapsed_and_rtt_once() {
        let mut clock = FakeClock::new(1_000, 5_000, Some(20), 100);
        let observation = clock.capture_lease_observation(5_500).unwrap();
        clock.advance_ms(30);
        assert_eq!(clock.remaining_lease_ms(&observation, 1).unwrap(), 450);
    }

    #[test]
    fn fake_clock_revalidate_new_sample_resets_elapsed_origin() {
        let mut clock = FakeClock::new(1_000, 5_000, Some(20), 100);
        let first = clock.capture_lease_observation(5_500).unwrap();
        clock.advance_ms(40);
        let second = clock.capture_lease_observation(5_500).unwrap();
        assert_ne!(
            first.sample.captured_at_mono_ms,
            second.sample.captured_at_mono_ms
        );
        assert_eq!(clock.remaining_lease_ms(&second, 1).unwrap(), 440);
    }

    #[test]
    fn conservative_now_helper_is_exact_and_checked() {
        let sample = LedgerTimeSample {
            ledger_time_upper_bound_ms: 5_000,
            captured_at_mono_ms: 1_000,
            rtt_upper_bound_ms: Some(20),
            valid_until_mono_ms: 1_100,
        };
        assert_eq!(conservative_now_ms(1_030, &sample).unwrap(), 5_050);

        let overflowing = LedgerTimeSample {
            ledger_time_upper_bound_ms: u64::MAX,
            ..sample.clone()
        };
        assert_eq!(
            conservative_now_ms(1_000, &overflowing),
            Err(ClockError::InvalidInterval)
        );
    }

    #[test]
    fn fake_clock_stale_missing_rewind_and_insufficient_are_fail_closed() {
        let mut clock = FakeClock::new(1_000, 5_000, Some(20), 10);
        let observation = clock.capture_lease_observation(5_100).unwrap();
        clock.advance_ms(11);
        assert_eq!(
            clock.remaining_lease_ms(&observation, 1),
            Err(ClockError::StaleSample)
        );

        let mut missing = FakeClock::new(1_000, 5_000, None, 100);
        let missing_sample = missing.capture_lease_observation(5_100).unwrap();
        assert_eq!(
            missing.remaining_lease_ms(&missing_sample, 1),
            Err(ClockError::MissingRttUpperBound)
        );

        let mut rewound = FakeClock::new(1_000, 5_000, Some(20), 100);
        let rewound_sample = rewound.capture_lease_observation(5_100).unwrap();
        rewound.rewind_monotonic_ms(1);
        assert_eq!(
            rewound.remaining_lease_ms(&rewound_sample, 1),
            Err(ClockError::ClockRewind)
        );

        let mut tight = FakeClock::new(1_000, 5_000, Some(20), 100);
        let tight_sample = tight.capture_lease_observation(5_100).unwrap();
        assert_eq!(
            tight.remaining_lease_ms(&tight_sample, 81),
            Err(ClockError::InsufficientLease)
        );
    }
}
