//! Lease lower bounds from one database response and monotonic elapsed time.
//! No wall clock is read here. Observations are process-local, never durable permits.
use std::cell::Cell;
use std::rc::Rc;
use std::sync::Arc;
use std::time::{Duration, Instant};

use crate::types::ClaimToken;

#[derive(Clone)]
pub struct OwnerEpoch(Arc<()>);
impl Default for OwnerEpoch {
    fn default() -> Self {
        Self::new()
    }
}
impl OwnerEpoch {
    pub fn new() -> Self {
        Self(Arc::new(()))
    }
    pub fn same(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.0, &other.0)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ClockError {
    InvalidTime,
    MonotonicOrder,
    Overflow,
    StaleReader,
    DifferentEpoch,
    DifferentEffect,
    DifferentToken,
    InvalidTimeout,
}

/// An exact finite PostgreSQL timestamptz, in microseconds after 2000-01-01 UTC.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PgMicros(i64);
impl PgMicros {
    pub fn from_binary(raw: &[u8]) -> Result<Self, ClockError> {
        let bytes: [u8; 8] = raw.try_into().map_err(|_| ClockError::InvalidTime)?;
        let value = i64::from_be_bytes(bytes);
        // PostgreSQL's finite timestamp range; the end is exclusive.
        if !(-211_813_488_000_000_000..9_223_371_331_200_000_000).contains(&value) {
            return Err(ClockError::InvalidTime);
        }
        Ok(Self(value))
    }
    pub fn value(self) -> i64 {
        self.0
    }
    /// PostgreSQL JSON datetime strings use ISO output independently of DateStyle.
    /// Missing timezone, infinity, BC dates and invalid calendar/time values refuse admission.
    pub fn from_json_timestamp(text: &str) -> Result<Self, ClockError> {
        parse_timestamp(text).map(Self)
    }
}

fn digits(raw: &[u8]) -> Result<i64, ClockError> {
    if raw.is_empty() || !raw.iter().all(u8::is_ascii_digit) {
        return Err(ClockError::InvalidTime);
    }
    raw.iter().try_fold(0i64, |n, x| {
        n.checked_mul(10)
            .and_then(|n| n.checked_add(i64::from(x - b'0')))
            .ok_or(ClockError::Overflow)
    })
}
fn parse_timestamp(text: &str) -> Result<i64, ClockError> {
    let b = text.as_bytes();
    if b.len() < 20
        || b.get(4) != Some(&b'-')
        || b.get(7) != Some(&b'-')
        || !matches!(b.get(10), Some(b'T' | b' '))
        || b.get(13) != Some(&b':')
        || b.get(16) != Some(&b':')
    {
        return Err(ClockError::InvalidTime);
    }
    let year = digits(&b[0..4])?;
    let month = digits(&b[5..7])?;
    let day = digits(&b[8..10])?;
    let hour = digits(&b[11..13])?;
    let minute = digits(&b[14..16])?;
    let second = digits(&b[17..19])?;
    let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    let max_day = match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => {
            if leap {
                29
            } else {
                28
            }
        }
        _ => return Err(ClockError::InvalidTime),
    };
    if year == 0 || day < 1 || day > max_day || hour > 23 || minute > 59 || second > 59 {
        return Err(ClockError::InvalidTime);
    }
    let mut at = 19;
    let mut micros = 0;
    if b.get(at) == Some(&b'.') {
        at += 1;
        let start = at;
        while b.get(at).is_some_and(u8::is_ascii_digit) {
            at += 1;
        }
        let width = at - start;
        if !(1..=6).contains(&width) {
            return Err(ClockError::InvalidTime);
        }
        micros = digits(&b[start..at])? * 10i64.pow((6 - width) as u32);
    }
    let offset = match b.get(at) {
        Some(b'Z') if at + 1 == b.len() => 0,
        Some(b'+' | b'-') => {
            let sign = if b[at] == b'+' { 1 } else { -1 };
            at += 1;
            let tail = &b[at..];
            if !matches!(tail.len(), 2 | 5 | 8)
                || (tail.len() >= 5 && tail[2] != b':')
                || (tail.len() == 8 && tail[5] != b':')
            {
                return Err(ClockError::InvalidTime);
            }
            let hours = digits(&tail[..2])?;
            let mins = if tail.len() >= 5 {
                digits(&tail[3..5])?
            } else {
                0
            };
            let secs = if tail.len() == 8 {
                digits(&tail[6..8])?
            } else {
                0
            };
            if hours > 15 || mins > 59 || secs > 59 {
                return Err(ClockError::InvalidTime);
            }
            sign * (hours * 3600 + mins * 60 + secs)
        }
        _ => return Err(ClockError::InvalidTime),
    };
    // Gregorian civil date -> days since Unix epoch (integer-only, including pre-epoch dates).
    let y = year - i64::from(month <= 2);
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let m = month + if month > 2 { -3 } else { 9 };
    let doy = (153 * m + 2) / 5 + day - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    let unix_days = era * 146097 + doe - 719468;
    let pg_days = unix_days - 10957;
    pg_days
        .checked_mul(86400)
        .and_then(|n| n.checked_add(hour * 3600 + minute * 60 + second - offset))
        .and_then(|n| n.checked_mul(1_000_000))
        .and_then(|n| n.checked_add(micros))
        .ok_or(ClockError::Overflow)
}

fn conservative_micros(duration: Duration) -> Result<i128, ClockError> {
    let nanos = duration.as_nanos();
    let micros = nanos.checked_add(999).ok_or(ClockError::Overflow)? / 1000;
    i128::try_from(micros).map_err(|_| ClockError::Overflow)
}

/// Borrowed reader generation is invalidated before every new database operation.
/// This is a qualification check in addition to (never instead of) protocol IDLE.
/// OG-8 additive non-Send generation witness. It exposes no mutable access and
/// exists only so a tool-spawn admission remains bound to the exact reader
/// generation while held synchronously before process start.
pub(crate) struct LeaseGenerationRef {
    generation: Rc<Cell<u64>>,
    reader_generation: u64,
}

impl LeaseGenerationRef {
    pub(crate) fn current(&self) -> bool {
        self.generation.get() == self.reader_generation
    }
}

pub struct LeaseObservation {
    epoch: OwnerEpoch,
    effect: String,
    token: ClaimToken,
    generation: Rc<Cell<u64>>,
    reader_generation: u64,
    received: Instant,
    remaining_receive_us: i128,
    full_rpc_us: i128,
}
impl LeaseObservation {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn observed(
        epoch: OwnerEpoch,
        effect: String,
        token: ClaimToken,
        generation: Rc<Cell<u64>>,
        reader_generation: u64,
        lease: PgMicros,
        server: PgMicros,
        started: Instant,
        received: Instant,
    ) -> Result<Self, ClockError> {
        let rtt = received
            .checked_duration_since(started)
            .ok_or(ClockError::MonotonicOrder)?;
        let full_rpc_us = conservative_micros(rtt)?;
        let remaining_receive_us = i128::from(lease.0)
            .checked_sub(i128::from(server.0))
            .and_then(|n| n.checked_sub(full_rpc_us))
            .ok_or(ClockError::Overflow)?;
        Ok(Self {
            epoch,
            effect,
            token,
            generation,
            reader_generation,
            received,
            remaining_receive_us,
            full_rpc_us,
        })
    }
    pub(crate) fn generation_ref(&self) -> LeaseGenerationRef {
        LeaseGenerationRef {
            generation: Rc::clone(&self.generation),
            reader_generation: self.reader_generation,
        }
    }
    pub fn full_rpc_micros(&self) -> i128 {
        self.full_rpc_us
    }
    pub fn remaining_at_receive_micros(&self) -> i128 {
        self.remaining_receive_us
    }
    pub fn remaining_micros(
        &self,
        epoch: &OwnerEpoch,
        effect: &str,
        token: &ClaimToken,
        now: Instant,
    ) -> Result<i128, ClockError> {
        if !self.epoch.same(epoch) {
            return Err(ClockError::DifferentEpoch);
        }
        if self.effect != effect {
            return Err(ClockError::DifferentEffect);
        }
        if &self.token != token {
            return Err(ClockError::DifferentToken);
        }
        if self.generation.get() != self.reader_generation {
            return Err(ClockError::StaleReader);
        }
        let elapsed = now
            .checked_duration_since(self.received)
            .ok_or(ClockError::MonotonicOrder)?;
        Ok(self
            .remaining_receive_us
            .checked_sub(conservative_micros(elapsed)?)
            .ok_or(ClockError::Overflow)?)
    }
    pub fn remaining_ms(
        &self,
        epoch: &OwnerEpoch,
        effect: &str,
        token: &ClaimToken,
        now: Instant,
    ) -> Result<i128, ClockError> {
        Ok(self
            .remaining_micros(epoch, effect, token, now)?
            .div_euclid(1000))
    }
    pub fn allows(
        &self,
        epoch: &OwnerEpoch,
        effect: &str,
        token: &ClaimToken,
        now: Instant,
        path: Admission,
        required_ms: i64,
    ) -> Result<bool, ClockError> {
        if required_ms < 0 {
            return Err(ClockError::InvalidTimeout);
        }
        let remaining = self.remaining_ms(epoch, effect, token, now)?;
        Ok(match path {
            Admission::Resume => remaining > i128::from(required_ms),
            Admission::PrepareModel | Admission::LeaseOk | Admission::ToolSpawn => {
                remaining >= i128::from(required_ms)
            }
        })
    }
}
#[derive(Clone, Copy, Debug)]
pub enum Admission {
    Resume,
    PrepareModel,
    LeaseOk,
    ToolSpawn,
}

fn timeout_millis(timeout_s: f64) -> Result<f64, ClockError> {
    if !timeout_s.is_finite() || timeout_s <= 0.0 {
        return Err(ClockError::InvalidTimeout);
    }
    let millis = timeout_s * 1000.0;
    if !millis.is_finite() || millis.ceil() >= (i64::MAX - 5000) as f64 {
        return Err(ClockError::Overflow);
    }
    Ok(millis)
}
pub fn worker_requirement_ms(timeout_s: f64) -> Result<i64, ClockError> {
    Ok(timeout_millis(timeout_s)?.trunc() as i64 + 5000)
}
pub fn lease_requirement_ms(timeout_s: f64) -> Result<i64, ClockError> {
    Ok(timeout_millis(timeout_s)?.ceil() as i64 + 5000)
}
pub fn tool_requirement_ms(timeout_ms: i64) -> Result<i64, ClockError> {
    if !(1..=300000).contains(&timeout_ms) {
        return Err(ClockError::InvalidTimeout);
    }
    timeout_ms.checked_add(5000).ok_or(ClockError::Overflow)
}
pub fn claim_lease_ms(model: bool, adapter_timeout_s: Option<f64>) -> Result<i64, ClockError> {
    if model && let Some(seconds) = adapter_timeout_s {
        // DeepSeekAdapter.lease_ms has its own (0,239] contract.
        if !seconds.is_finite() || seconds <= 0.0 || seconds > 239.0 {
            return Err(ClockError::InvalidTimeout);
        }
        return Ok(((seconds.ceil() as i64 + 60) * 1000).min(300000));
    }
    Ok(30000)
}

#[cfg(feature = "gate-fake")]
pub mod gate {
    use super::*;
    /// Gate-only construction, not deserialization of a durable/IPC qualification.
    pub fn sample(
        epoch: OwnerEpoch,
        effect: String,
        token: ClaimToken,
        lease: i64,
        server: i64,
        rtt: Duration,
        age: Duration,
    ) -> Result<(LeaseObservation, Instant), ClockError> {
        let start = Instant::now();
        let receive = start.checked_add(rtt).ok_or(ClockError::Overflow)?;
        let now = receive.checked_add(age).ok_or(ClockError::Overflow)?;
        let value = LeaseObservation::observed(
            epoch,
            effect,
            token,
            Rc::new(Cell::new(1)),
            1,
            PgMicros::from_binary(&lease.to_be_bytes())?,
            PgMicros::from_binary(&server.to_be_bytes())?,
            start,
            receive,
        )?;
        Ok((value, now))
    }
    pub fn received(sample: &LeaseObservation) -> Instant {
        sample.received
    }
    pub fn reversed(epoch: OwnerEpoch, token: ClaimToken) -> Result<(), ClockError> {
        let start = Instant::now();
        let end = start
            .checked_sub(Duration::from_millis(1))
            .ok_or(ClockError::MonotonicOrder)?;
        LeaseObservation::observed(
            epoch,
            "effect".into(),
            token,
            Rc::new(Cell::new(1)),
            1,
            PgMicros(1),
            PgMicros(0),
            start,
            end,
        )
        .map(|_| ())
    }
    pub fn invalidate(sample: &LeaseObservation) {
        sample.generation.set(sample.reader_generation + 1);
    }
}
