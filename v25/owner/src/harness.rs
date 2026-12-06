//! Harness-facing owner injection points.
//!
//! This is intentionally not the E3 vector runner. It only gives narrow unit
//! tests (and the later conformance harness) deterministic owner-phase points
//! at which a crash can be simulated. A crash injection is represented as an
//! error; the caller then drops the owner instance, losing all ephemeral
//! permits and guard tokens exactly as a same-thread restart harness must.

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum OwnerPoint {
    Admission,
    Claim,
    AfterClaimBeforeBoundary,
    BoundaryCommit,
    AfterBoundaryBeforeIdleGuard,
    IdleGuardEnter,
    ClockSample,
    Revalidate,
    ExecutorBeforeExternalIo,
    ExecutorAfterExternalIoBeforeEvidence,
    EvidenceAppend,
    EvidenceAppendBeforeWrite,
    EvidenceAppendAfterWriteBeforeFsync,
    EvidenceAppendAfterFsyncBeforeAck,
    IdleGuardExit,
    LedgerReceipt,
    AfterLedgerReceiptBeforeSettle,
    Settle,
    RecoveryReread,
    SuccessorReconcile,
}

#[derive(Clone, Debug, Default)]
pub struct OwnerHarness {
    crash_at: Option<OwnerPoint>,
    events: Vec<OwnerPoint>,
}

impl OwnerHarness {
    pub fn with_crash_at(point: OwnerPoint) -> Self {
        Self {
            crash_at: Some(point),
            events: Vec::new(),
        }
    }

    pub fn inject_crash_at(&mut self, point: OwnerPoint) {
        self.crash_at = Some(point);
    }

    pub(crate) fn record(&mut self, point: OwnerPoint) -> bool {
        self.events.push(point);
        if self.crash_at == Some(point) {
            self.crash_at = None;
            return true;
        }
        false
    }

    pub fn events(&self) -> &[OwnerPoint] {
        &self.events
    }

    pub fn position(&self, point: OwnerPoint) -> Option<usize> {
        self.events.iter().position(|event| *event == point)
    }
}
