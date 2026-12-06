//! Reference owner foundation for the V25 external execution core.
//!
//! This crate is deliberately small, synchronous, and single-threaded. It
//! orchestrates the core ports in the design order but does not provide a
//! PostgreSQL adapter, network client, provider integration, daemon, async
//! runtime, wasm runtime, or production durability claim.

pub mod failover;
pub mod faults;
pub mod harness;
pub mod owner;
pub mod recovery;

pub use owner::{
    AdmissionReport, DispatchReport, DispatchRequest, OwnerError, OwnerLedgerPort, OwnerPath,
    ReferenceOwner, TerminalSettlement,
};
pub use recovery::{RecoveryClassification, RecoveryReport, RecoveryRequest};
