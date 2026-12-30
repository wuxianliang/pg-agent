//! Native capability issuance, binding and parent/child intersection (G7-3).
//!
//! A handle is an opaque `u64` index the root or a host child receives in its
//! `v29-g7-host-step-input-v1` wrapper. Every handle carries an authoritative
//! record built only from the registration row and the resolved target: the
//! operation, the canonical resource, the principal scope, the registration
//! identity, the expiry and the admitted child bytes. A guest never supplies any
//! of those fields, so a handle cannot be pointed at another artifact, another
//! CAS path, another operation, another resource or another principal.
//!
//! The child set is the parent set intersected with the child's own binding:
//! only grants with the same (op, resource, principal scope) triple survive, and
//! the grant that admitted the child is consumed at that boundary so a child can
//! never re-acquire its own entry. The set is therefore monotonically narrowing
//! down the tree, which is what bounds reentry without trusting depth counters
//! the guest can influence.
//!
//! This module reads no catalog and runs no SQL: resolution happens before any
//! guest frame exists and hands the finished grants here.

use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;
use std::time::{SystemTime, UNIX_EPOCH};

use sha2::{Digest, Sha256};

use crate::query_log::QueryBinding;
use crate::trust_chain::{ChildTarget, ExecutionIdentity};

/// Domain separation for issued handles.
pub const HANDLE_DOMAIN: &str = "v29-g7-capability-handle-v1";

/// One resolved target plus the reason it cannot be a library-internal body.
#[derive(Clone)]
pub enum Resolution {
    Body(ChildTarget),
    /// A registered read-only query. The binding is immutable and shared, so
    /// delegation down the tree never clones the frozen SQL.
    Query(Rc<QueryBinding>),
    /// Identified only so the tree can refuse and finish. No dispatch happens.
    External(&'static str),
}

/// Which import a handle may be used with. A query handle used with `invoke`,
/// or the reverse, is a kind mismatch and ends the root.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Invoke = 1,
    Query = 2,
}

impl Kind {
    pub fn code(self) -> u8 {
        self as u8
    }
}

/// One authoritative capability record bound to exactly one handle.
#[derive(Clone)]
pub struct Grant {
    pub handle: u64,
    pub op: String,
    pub resource: String,
    pub principal_scope: String,
    pub registration_id: String,
    pub registration_version: i64,
    pub registration_digest: String,
    /// Registration expiry as Unix microseconds. Checked again at every call.
    pub expires_micros: i64,
    pub resolution: Resolution,
    pub identity: ExecutionIdentity,
}

impl Grant {
    /// The narrowing key. A child is only handed grants for the same
    /// (op, resource, principal scope) triple, which is itself a subset of what
    /// the parent held: no sibling operation or principal can widen it.
    pub fn narrowing_key(&self) -> (&str, &str, &str) {
        (&self.op, &self.resource, &self.principal_scope)
    }

    pub fn external_reason(&self) -> Option<&'static str> {
        match &self.resolution {
            Resolution::Body(_) | Resolution::Query(_) => None,
            Resolution::External(reason) => Some(reason),
        }
    }

    /// The import this grant is usable with.
    pub fn kind(&self) -> Kind {
        match &self.resolution {
            Resolution::Query(_) => Kind::Query,
            _ => Kind::Invoke,
        }
    }

    pub fn expired(&self, now_micros: i64) -> bool {
        self.expires_micros <= now_micros
    }

    /// Domain-separated context of one admitted level. It records which
    /// registration admitted the frame, so a frame row names its own authority.
    pub fn context_digest(&self, root_context: &str, depth: u32) -> String {
        let mut hasher = Sha256::new();
        hasher.update(b"v29-g7-capability-context-v1");
        hasher.update(b"\n");
        hasher.update(root_context.as_bytes());
        hasher.update(b"\n");
        hasher.update(depth.to_be_bytes());
        hasher.update(b"\n");
        hasher.update(self.registration_id.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.registration_version.to_string().as_bytes());
        hasher.update(b"\n");
        hasher.update(self.registration_digest.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.resource.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.principal_scope.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.backend_pid.to_string().as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.run_id.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.effect_id.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.attempt_id.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.fence.to_string().as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.pin_id.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.approval_id.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.attestation_id.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.contract_digest.as_bytes());
        hasher.update(b"\n");
        hasher.update(self.identity.descriptor_digest.as_bytes());
        let digest = hasher.finalize();
        let mut out = String::with_capacity(64);
        const HEX: &[u8] = b"0123456789abcdef";
        for byte in digest {
            out.push(HEX[(byte >> 4) as usize] as char);
            out.push(HEX[(byte & 0x0f) as usize] as char);
        }
        out
    }
}

/// The authoritative principal scope of the executing backend.
///
/// Read natively from the session identity, never from the host envelope or the
/// guest. A registration whose `principal_scope` is a different token is simply
/// not granted to this root.
pub fn principal_token(session_user: &str) -> String {
    format!("principal:{session_user}")
}

/// A registration is usable only when its scope is this root's principal token.
pub fn scope_matches(registration_scope: &str, principal: &str) -> bool {
    !registration_scope.is_empty() && registration_scope == principal
}

/// The canonical resource key of a target is its admitted artifact world. A
/// registration naming any other resource is refused instead of granted.
pub fn resource_matches(registration_resource: &str, world: &str) -> bool {
    !registration_resource.is_empty() && registration_resource == world
}

/// Deterministic, collision-checked handle issuance.
///
/// The seed is a fresh per-root UUID that never appears in the wrapper, mixed
/// with the registration label and an attempt counter. Two handles in one tree
/// cannot collide, and a guest cannot derive a neighbouring handle from the ones
/// it holds.
pub struct Handles {
    seed: String,
    taken: BTreeSet<u64>,
}

impl Handles {
    pub fn new(seed: &str) -> Self {
        Self {
            seed: seed.to_string(),
            taken: BTreeSet::new(),
        }
    }

    pub fn next(&mut self, label: &str) -> u64 {
        for attempt in 0u32..64 {
            let mut hasher = Sha256::new();
            hasher.update(HANDLE_DOMAIN.as_bytes());
            hasher.update(b"\n");
            hasher.update(self.seed.as_bytes());
            hasher.update(b"\n");
            hasher.update(label.as_bytes());
            hasher.update(b"\n");
            hasher.update(attempt.to_be_bytes());
            let digest = hasher.finalize();
            let mut bytes = [0u8; 8];
            bytes.copy_from_slice(&digest[..8]);
            let candidate = u64::from_be_bytes(bytes);
            if candidate != 0 && self.taken.insert(candidate) {
                return candidate;
            }
        }
        // Unreachable in practice: 64 independent draws cannot all collide.
        0
    }
}

/// Intersect the parent set with the child's own binding.
///
/// Keeps only grants for the consumed grant's resource and principal scope, and
/// consumes the grant that admitted the child: that capability is spent at its
/// boundary and is never re-delegated, so every level holds a strict subset of
/// its parent's set - smaller by exactly the consumed grant. Nothing a guest
/// sends can widen this: a guest only ever names handles from the map this
/// function produced, so the tree can descend at most `handle_count` levels and
/// is additionally capped by the frame depth.
pub fn intersect(parent: &BTreeMap<u64, Grant>, consumed: &Grant) -> BTreeMap<u64, Grant> {
    let key = consumed.narrowing_key();
    parent
        .iter()
        .filter(|(_, grant)| grant.narrowing_key() == key)
        .filter(|(handle, _)| **handle != consumed.handle)
        .map(|(handle, grant)| (*handle, grant.clone()))
        .collect()
}

/// Current wall clock in Unix microseconds, used only for expiry re-checks.
pub fn now_micros() -> i64 {
    match SystemTime::now().duration_since(UNIX_EPOCH) {
        Ok(delta) => i64::try_from(delta.as_micros()).unwrap_or(i64::MAX),
        Err(_) => 0,
    }
}

/// Why a handle was refused. Every variant is a closed, terminal answer.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Refusal {
    UnknownHandle,
    OperationMismatch,
    ResourceMismatch,
    PrincipalMismatch,
    Expired,
    KindMismatch,
}

impl Refusal {
    pub fn code(self) -> &'static str {
        match self {
            Refusal::UnknownHandle => "handle_unknown",
            Refusal::OperationMismatch => "operation_not_registered",
            Refusal::ResourceMismatch => "capability_resource_mismatch",
            Refusal::PrincipalMismatch => "capability_principal_mismatch",
            Refusal::Expired => "capability_expired",
            Refusal::KindMismatch => "capability_kind_mismatch",
        }
    }
}

/// Validate one `invoke(handle, op, payload)` against the authoritative record.
///
/// `expected` fixes the import the handle must belong to, so a query handle
/// presented to `invoke` (or the reverse) is refused before anything runs.
pub fn authorize<'a>(
    grants: &'a BTreeMap<u64, Grant>,
    principal: &str,
    handle: u64,
    op: &str,
    now_micros: i64,
    expected: Kind,
) -> Result<&'a Grant, Refusal> {
    let grant = grants.get(&handle).ok_or(Refusal::UnknownHandle)?;
    if grant.kind() != expected {
        return Err(Refusal::KindMismatch);
    }
    if grant.op != op {
        return Err(Refusal::OperationMismatch);
    }
    if !scope_matches(&grant.principal_scope, principal) {
        return Err(Refusal::PrincipalMismatch);
    }
    if grant.expired(now_micros) {
        return Err(Refusal::Expired);
    }
    Ok(grant)
}
