//! PostgreSQL ledger transport for the native owner runtime.
//!
//! The dylib never links a database driver: every operation is a callback into the
//! Python side, which owns the one `psycopg2` connection permitted by the single
//! loader rule. This module therefore owns exactly two things — the wire shape of
//! each operation and the ordering that makes create-before-claim observable.
//!
//! The permit itself never appears here. `DispatchPermit::new` is crate-private in
//! `v25-core`, so a permit cannot be minted outside that crate and is deliberately
//! not a payload of any callback (see the G3-S6 deviation note in the ledger).

use std::ffi::c_void;

/// A portable callback: `(op, request_utf8) -> response_utf8`.
///
/// The response is owned by the callee and remains valid until the next call, which
/// keeps the contract simple and allocation-free on the Rust side.
pub type LedgerCall =
    extern "C" fn(op: u32, request: *const u8, request_len: usize, out: *mut u8, out_cap: usize) -> i64;

pub const OP_CREATE: u32 = 1;
pub const OP_CLAIM: u32 = 2;
pub const OP_READ_STATE: u32 = 3;
pub const OP_APPEND_EVIDENCE: u32 = 4;
pub const OP_RECONCILE_READ: u32 = 5;
pub const OP_CLOCK_MS: u32 = 6;
pub const OP_TXN_OPEN: u32 = 7;

pub const SUCCESS: i64 = 0;
pub const REFUSED: i64 = -1;
pub const CONFLICT: i64 = -2;
pub const UNKNOWN: i64 = -3;
pub const NO_TRANSACTION: i64 = -4;

const LEGACY_WIRE_SCHEMA: &str = "v29-exec-legacy-ledger/v1";
const LEGACY_STATES: &[&str] = &[
    "planned",
    "boundary_committed",
    "executing",
    "evidence_ready",
    "settled",
    "visibility_unknown",
    "unknown",
    "compensating",
    "compensation_not_sent",
    "resolved_not_sent",
    "resolved",
];

/// Outcome of one ledger step, as the owner runtime sees it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Step {
    Committed,
    Refused,
    Conflict,
    /// The caller cannot know whether the write landed. Never treat this as success.
    Unknown,
}

impl Step {
    fn from_code(code: i64) -> Step {
        match code {
            SUCCESS => Step::Committed,
            CONFLICT => Step::Conflict,
            UNKNOWN => Step::Unknown,
            _ => Step::Refused,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct StateObservation {
    state: String,
    generation: u64,
}

fn parse_decimal_u64(text: &str) -> Option<u64> {
    if text.is_empty() || !text.bytes().all(|byte| byte.is_ascii_digit()) {
        return None;
    }
    if text.len() > 1 && text.starts_with('0') {
        return None;
    }
    text.parse().ok()
}

fn hex_value(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        _ => None,
    }
}

fn decode_hex(text: &str) -> Option<Vec<u8>> {
    let bytes = text.as_bytes();
    if bytes.len() % 2 != 0 {
        return None;
    }
    let mut decoded = Vec::with_capacity(bytes.len() / 2);
    for pair in bytes.chunks_exact(2) {
        decoded.push((hex_value(pair[0])? << 4) | hex_value(pair[1])?);
    }
    Some(decoded)
}

fn component<'a>(part: Option<&'a str>, prefix: &str) -> Option<&'a str> {
    part?.strip_prefix(prefix)
}

fn parse_state_response(
    response: &[u8],
    expected_op: u32,
    expected_execution_id: &str,
) -> Option<StateObservation> {
    // Fixed-order tagged text: schema|op=<decimal>|execution_id=<hex>|state=<closed>|generation=<decimal>.
    // Hex encoding keeps the association exact even when the execution id contains a delimiter.
    let text = std::str::from_utf8(response).ok()?;
    let mut parts = text.split('|');
    if parts.next() != Some(LEGACY_WIRE_SCHEMA) {
        return None;
    }
    let op_text = component(parts.next(), "op=")?;
    let response_op = u32::try_from(parse_decimal_u64(op_text)?).ok()?;
    if response_op != expected_op {
        return None;
    }
    let id_hex = component(parts.next(), "execution_id=")?;
    let id_bytes = decode_hex(id_hex)?;
    if std::str::from_utf8(&id_bytes).ok()? != expected_execution_id {
        return None;
    }
    let state = component(parts.next(), "state=")?;
    if !LEGACY_STATES.contains(&state) {
        return None;
    }
    let generation_text = component(parts.next(), "generation=")?;
    let generation = parse_decimal_u64(generation_text)?;
    if generation == 0 || parts.next().is_some() {
        return None;
    }
    Some(StateObservation { state: state.to_owned(), generation })
}

fn parse_append_response(
    response: &[u8],
    expected_execution_id: &str,
    expected_evidence_ref: &str,
) -> bool {
    let text = std::str::from_utf8(response).ok();
    let Some(text) = text else { return false };
    let mut parts = text.split('|');
    if parts.next() != Some(LEGACY_WIRE_SCHEMA) {
        return false;
    }
    let valid = (|| {
        let op_text = component(parts.next(), "op=")?;
        let response_op = u32::try_from(parse_decimal_u64(op_text)?).ok()?;
        if response_op != OP_APPEND_EVIDENCE {
            return None;
        }
        let id_hex = component(parts.next(), "execution_id=")?;
        let id_bytes = decode_hex(id_hex)?;
        if std::str::from_utf8(&id_bytes).ok()? != expected_execution_id {
            return None;
        }
        let ref_hex = component(parts.next(), "evidence_ref=")?;
        let ref_bytes = decode_hex(ref_hex)?;
        if std::str::from_utf8(&ref_bytes).ok()? != expected_evidence_ref {
            return None;
        }
        if parts.next().is_some() {
            return None;
        }
        Some(())
    })();
    valid.is_some()
}

fn projection(observation: &StateObservation) -> Vec<u8> {
    format!("{}:{}", observation.state, observation.generation).into_bytes()
}

/// The owner runtime's view of the ledger.
pub struct LedgerTransport {
    callback: LedgerCall,
}

impl LedgerTransport {
    pub fn new(callback: LedgerCall) -> Self {
        LedgerTransport { callback }
    }

    /// Call one operation and return exactly the bytes the callee reported.
    ///
    /// A non-negative callback result is only a length.  It is never, by itself, an
    /// operation success: zero length, an oversize claim, and malformed positive bytes
    /// are transport uncertainty.  Operation-specific validators below decide whether
    /// the complete untruncated bytes are a valid acknowledgement for this invocation.
    fn call(&self, op: u32, request: &[u8]) -> (Step, Vec<u8>) {
        let mut buffer = [0u8; 4096];
        let code = (self.callback)(op, request.as_ptr(), request.len(), buffer.as_mut_ptr(), buffer.len());
        if code < 0 {
            return (Step::from_code(code), Vec::new());
        }
        if code == 0 || code as usize > buffer.len() {
            return (Step::Unknown, Vec::new());
        }
        let length = code as usize;
        if buffer[length..].iter().any(|byte| *byte != 0) {
            return (Step::Unknown, Vec::new());
        }
        (Step::Committed, buffer[..length].to_vec())
    }

    fn state_observation(
        &self,
        op: u32,
        request: &[u8],
        external_execution_id: &str,
    ) -> (Step, Vec<u8>, Option<StateObservation>) {
        let (step, response) = self.call(op, request);
        if step != Step::Committed {
            return (step, response, None);
        }
        match parse_state_response(&response, op, external_execution_id) {
            Some(observation) => {
                let projected = projection(&observation);
                (Step::Committed, projected, Some(observation))
            }
            None => (Step::Unknown, Vec::new(), None),
        }
    }

    /// Create the obligation before any claim. This ordering is the whole point: a
    /// claim that leads to a create would leave an unowned external identity.
    pub fn create_obligation(&self, external_execution_id: &str) -> (Step, Vec<u8>) {
        let (step, body, observation) =
            self.state_observation(OP_CREATE, external_execution_id.as_bytes(), external_execution_id);
        if step != Step::Committed {
            return (step, body);
        }
        match observation {
            Some(observed) if observed.state == "planned" && observed.generation == 1 => {
                (Step::Committed, body)
            }
            _ => (Step::Unknown, Vec::new()),
        }
    }

    /// Claim with an expected generation (CAS).
    pub fn claim(&self, external_execution_id: &str, expected_generation: u64) -> (Step, Vec<u8>) {
        let Some(next_generation) = expected_generation.checked_add(1) else {
            return (Step::Refused, Vec::new());
        };
        let request = format!("{external_execution_id}\u{1f}{expected_generation}");
        let (step, body, observation) =
            self.state_observation(OP_CLAIM, request.as_bytes(), external_execution_id);
        if step != Step::Committed {
            return (step, body);
        }
        match observation {
            Some(observed) if observed.state == "executing" && observed.generation == next_generation => {
                (Step::Committed, body)
            }
            _ => (Step::Unknown, Vec::new()),
        }
    }

    /// Read the durable state back. Recovery is always a reread, never a guess.
    pub fn read_state(&self, external_execution_id: &str) -> (Step, Vec<u8>) {
        let (step, body, _observation) =
            self.state_observation(OP_READ_STATE, external_execution_id.as_bytes(), external_execution_id);
        (step, body)
    }

    /// Append one evidence reference for a settled execution.
    pub fn append_evidence(&self, execution_id: &str, evidence_ref: &str) -> (Step, Vec<u8>) {
        let request = format!("{execution_id}\u{1f}{evidence_ref}");
        let (step, response) = self.call(OP_APPEND_EVIDENCE, request.as_bytes());
        if step != Step::Committed {
            return (step, response);
        }
        if parse_append_response(&response, execution_id, evidence_ref) {
            (Step::Committed, b"appended".to_vec())
        } else {
            (Step::Unknown, Vec::new())
        }
    }

    /// Authoritative reread used by reconcile after a lost acknowledgement.
    pub fn reconcile_read(&self, external_execution_id: &str) -> (Step, Vec<u8>) {
        let (step, body, _observation) =
            self.state_observation(OP_RECONCILE_READ, external_execution_id.as_bytes(), external_execution_id);
        (step, body)
    }
}

/// A one-shot idle assertion. External IO must not share a database transaction, so
/// the runtime asks the transport whether a transaction is still open and refuses to
/// proceed when the answer cannot be proven.
pub struct IdleGuard {
    callback: LedgerCall,
}

impl IdleGuard {
    pub fn new(callback: LedgerCall) -> Self {
        IdleGuard { callback }
    }

    /// `true` only when the callback positively reports no open transaction.
    pub fn is_idle(&self) -> bool {
        let mut buffer = [0u8; 8];
        let code = (self.callback)(OP_TXN_OPEN, std::ptr::null(), 0, buffer.as_mut_ptr(), buffer.len());
        code == 0
    }

    /// Refuse to run an external action while a transaction is open.
    pub fn require_idle<T>(&self, action: impl FnOnce() -> T) -> Result<T, i64> {
        if !self.is_idle() {
            return Err(NO_TRANSACTION);
        }
        Ok(action())
    }
}

/// Milliseconds from the transport's clock.
pub fn clock_ms(callback: LedgerCall) -> Result<u64, i64> {
    let mut buffer = [0u8; 32];
    let code = (callback)(OP_CLOCK_MS, std::ptr::null(), 0, buffer.as_mut_ptr(), buffer.len());
    if code <= 0 || code as usize > buffer.len() {
        return Err(REFUSED);
    }
    let length = code as usize;
    if buffer[length..].iter().any(|byte| *byte != 0) {
        return Err(REFUSED);
    }
    let text = std::str::from_utf8(&buffer[..length]).map_err(|_| REFUSED)?;
    let value = parse_decimal_u64(text).ok_or(REFUSED)?;
    if value == 0 || value > i64::MAX as u64 {
        return Err(REFUSED);
    }
    Ok(value)
}

/// Dispatch one owner step in the order the contract requires.
///
/// `create -> claim -> (external action)`, with a reread on any lost acknowledgement.
/// A permit is deliberately absent: it cannot leave `v25-core`.
pub struct OwnerRuntime {
    pub ledger: LedgerTransport,
    pub guard: IdleGuard,
    callback: LedgerCall,
}

impl OwnerRuntime {
    pub fn new(callback: LedgerCall) -> Self {
        OwnerRuntime {
            ledger: LedgerTransport::new(callback),
            guard: IdleGuard::new(callback),
            callback,
        }
    }

    /// Create, then claim, then reread. Returns the observed generation, or the step
    /// that stopped the sequence.
    pub fn dispatch(
        &self,
        external_execution_id: &str,
        expected_generation: u64,
    ) -> Result<(Step, String), (Step, &'static str)> {
        let Some(next_generation) = expected_generation.checked_add(1) else {
            return Err((Step::Refused, "claim"));
        };
        let (created, _) = self.ledger.create_obligation(external_execution_id);
        if created != Step::Committed {
            return Err((created, "create"));
        }
        let (claimed, _) = self.ledger.claim(external_execution_id, expected_generation);
        match claimed {
            Step::Committed => {}
            Step::Unknown => {
                // A lost acknowledgement is never a success: reread before deciding.
                let (step, response) = self.ledger.reconcile_read(external_execution_id);
                if step != Step::Committed {
                    return Err((step, "reconcile"));
                }
                return Ok((Step::Unknown, String::from_utf8_lossy(&response).into_owned()));
            }
            other => return Err((other, "claim")),
        }
        let (step, response, observation) = self.ledger.state_observation(
            OP_READ_STATE,
            external_execution_id.as_bytes(),
            external_execution_id,
        );
        if step != Step::Committed {
            return Err((step, "read_state"));
        }
        match observation {
            Some(observed) if observed.state == "executing" && observed.generation == next_generation => {
                Ok((Step::Committed, String::from_utf8_lossy(&response).into_owned()))
            }
            _ => Err((Step::Unknown, "read_state")),
        }
    }

    /// Run an external action only when the transport is provably idle.
    pub fn external<T>(&self, action: impl FnOnce() -> T) -> Result<T, i64> {
        self.guard.require_idle(action)
    }

    pub fn clock(&self) -> Result<u64, i64> {
        clock_ms(self.callback)
    }
}

/// Keep the `c_void` import meaningful: callbacks are plain function pointers, so no
/// opaque context is threaded through them.
pub type OpaqueContext = *mut c_void;
