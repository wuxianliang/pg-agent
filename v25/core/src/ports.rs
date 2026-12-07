//! Logical ports for the V25 external execution core.
//!
//! These traits are deliberately small and do not expose SQL, bare database
//! connections, process spawning, provider APIs, or arbitrary filesystem
//! access. E1 supplies only fake/local implementations for conformance.

use crate::types::{
    BoundaryReceipt, CurrentAuth, DispatchPermit, EvidenceRecord, ExecutionObservationMetadata,
    ExecutionRecord, ExternalOutcome, LeaseObservation, OriginalIdentity, SettleReceipt,
};
use std::error::Error;
use std::fmt;

#[derive(Debug)]
pub enum ClaimResult {
    Claimed(DispatchPermit),
    Invalid(&'static str),
    Unknown(&'static str),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum BoundaryCommitResult {
    Committed(BoundaryReceipt),
    Replay(BoundaryReceipt),
    Conflict(&'static str),
    Unknown(&'static str),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum RevalidateResult {
    Valid {
        lease_observation: LeaseObservation,
        authorization_expiry_ms: u64,
    },
    Invalid(&'static str),
    Unknown(&'static str),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum SettleResult {
    Committed(SettleReceipt),
    Replay(SettleReceipt),
    Conflict(&'static str),
    StaleOwner(&'static str),
    Unknown(&'static str),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ReconcileResult {
    Adopted,
    Debt(&'static str),
    Conflict(&'static str),
    StaleOwner(&'static str),
    Unknown(&'static str),
}

/// Minimal ledger contract. Implementations must use CAS on the current fence
/// for every write and must never rewrite original identity to the current
/// fence. Recovery is by rereading durable ledger state, never by guessing
/// from a lost local acknowledgement.
pub trait LedgerPort {
    fn claim(&mut self, record: &ExecutionRecord, current_auth: &CurrentAuth) -> ClaimResult;

    fn commit_boundary(&mut self, permit: &mut DispatchPermit) -> BoundaryCommitResult;

    fn revalidate(
        &mut self,
        current_auth: &CurrentAuth,
        record: &ExecutionRecord,
    ) -> RevalidateResult;

    fn settle(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        outcome: ExternalOutcome,
        outcome_digest: &str,
    ) -> SettleResult;

    fn reconcile_original(
        &mut self,
        original_identity: &OriginalIdentity,
        current_auth: &CurrentAuth,
        evidence: &[EvidenceRecord],
    ) -> ReconcileResult;

    fn reread_record(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> Result<Option<ExecutionRecord>, PortError>;

    fn reread_boundary(
        &self,
        execution_id: &str,
        attempt: u32,
    ) -> Result<Option<BoundaryReceipt>, PortError>;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PortError {
    VisibilityFailure,
    CorruptState,
}

impl fmt::Display for PortError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::VisibilityFailure => "ledger visibility failure",
            Self::CorruptState => "ledger state is corrupt or incomplete",
        })
    }
}

impl Error for PortError {}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ClockError {
    StaleSample,
    MissingRttUpperBound,
    ClockRewind,
    InsufficientLease,
    InvalidInterval,
}

impl fmt::Display for ClockError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::StaleSample => "ledger time sample is stale",
            Self::MissingRttUpperBound => "ledger RTT upper bound is missing",
            Self::ClockRewind => "monotonic or ledger clock rewound",
            Self::InsufficientLease => {
                "remaining lease is smaller than action deadline plus cleanup margin"
            }
            Self::InvalidInterval => "ledger time interval cannot be conservatively deducted",
        })
    }
}

impl Error for ClockError {}

/// Conservative clock port. Implementations subtract ledger upper bound,
/// monotonic elapsed since capture, and the RTT upper bound exactly once.
pub trait Clock {
    fn monotonic_now_ms(&self) -> u64;

    fn capture_lease_observation(
        &mut self,
        lease_until_ms: u64,
    ) -> Result<LeaseObservation, ClockError>;

    fn remaining_lease_ms(
        &self,
        observation: &LeaseObservation,
        required_ms: u64,
    ) -> Result<u64, ClockError>;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum IdleGuardError {
    EnumerationFailure,
    ProbeFailure,
    NonIdleConnection,
    UnknownConnectionState,
    ConcurrentBorrower,
    InvalidGuard,
}

impl fmt::Display for IdleGuardError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::EnumerationFailure => "cannot enumerate controlled connections",
            Self::ProbeFailure => "controlled connection probe failed",
            Self::NonIdleConnection => "controlled connection is not IDLE",
            Self::UnknownConnectionState => "controlled connection state is unknown",
            Self::ConcurrentBorrower => "concurrent borrower detected inside idle guard",
            Self::InvalidGuard => "idle guard token is invalid or already closed",
        })
    }
}

impl Error for IdleGuardError {}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct IdleGuardLease {
    pub sequence: u64,
}

/// Fail-closed guard over every controlled connection that may hold execution
/// domain resources. The guard remains active until the external action has
/// ended and the owner is ready to re-enter a short ledger transaction.
pub trait IdleGuardPort {
    fn enter_guard(&mut self) -> Result<IdleGuardLease, IdleGuardError>;
    fn exit_guard(&mut self, lease: IdleGuardLease) -> Result<(), IdleGuardError>;
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum EvidenceError {
    CreateFailed,
    PermissionFailure,
    AppendFailed,
    PartialAppend,
    ReadFailed,
    MalformedRecord,
    AppendOnlyViolation,
}

impl fmt::Display for EvidenceError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::CreateFailed => "evidence initial O_EXCL create failed",
            Self::PermissionFailure => "evidence permission check failed",
            Self::AppendFailed => "evidence append failed",
            Self::PartialAppend => "evidence contains a partial append",
            Self::ReadFailed => "evidence is unreadable",
            Self::MalformedRecord => "evidence record is malformed",
            Self::AppendOnlyViolation => "evidence append-only invariant violated",
        })
    }
}

impl Error for EvidenceError {}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct EvidenceAppendReceipt {
    pub offset: u64,
    pub len: u64,
    pub sha256: String,
}

/// Append-only local JSONL evidence store. Evidence records are minimal
/// metadata/digests only; the port has no API for secrets or provider content.
pub trait EvidenceStore {
    fn append(&mut self, record: &EvidenceRecord) -> Result<EvidenceAppendReceipt, EvidenceError>;

    fn read_all(&self) -> Result<Vec<EvidenceRecord>, EvidenceError>;

    fn verify_integrity(&self) -> Result<(), EvidenceError>;
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ExecutionObservation {
    pub outcome: ExternalOutcome,
    pub response_digest: Option<String>,
    pub wire_sha256: String,
    pub external_io_count: u32,
    pub retry_count: u32,
    pub metadata: ExecutionObservationMetadata,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ExecutorRejection {
    MissingCommittedBoundary,
    BoundaryExecutionMismatch,
    AuthorizationExpired,
}

/// Executor port. The only callable shape accepts a committed boundary
/// receipt; implementations must not provide a second unauthenticated path.
pub trait Executor {
    fn execute(
        &mut self,
        boundary: Option<&BoundaryReceipt>,
        record: &ExecutionRecord,
    ) -> Result<ExecutionObservation, ExecutorRejection>;
}
