//! Closed E3 fault declaration and actual-consumption tracking.
//!
//! The controller is deliberately small and synchronous. Vector declarations
//! are validated against the plan's closed injection-point/action sets. A
//! conformance scenario consumes a fault only after observing the runtime
//! effect represented by that fault; consumption must happen in declaration
//! order and exactly once per declared fault.

use v25_core::fake::evidence::{EvidenceAppendInjection, FakeEvidenceStore};
use v25_core::strict_json::JsonValue;

pub const REQUIRED_E3_INJECTION_POINTS: &[&str] = &[
    "ledger.claim.before_commit",
    "ledger.claim.after_commit_before_ack",
    "owner.after_claim_before_boundary",
    "ledger.boundary.before_commit",
    "ledger.boundary.after_commit_before_ack",
    "owner.after_boundary_before_idle_guard",
    "idle_guard.enumerate",
    "idle_guard.probe",
    "idle_guard.borrow_during_guard",
    "clock.sample",
    "ledger.revalidate.before_return",
    "executor.before_external_io",
    "executor.after_external_io_before_evidence",
    "evidence.append.before_write",
    "evidence.append.partial_write",
    "evidence.append.after_write_before_fsync",
    "evidence.append.after_fsync_before_ack",
    "ledger.settle.before_commit",
    "ledger.settle.after_commit_before_ack",
    "owner.crash",
    "owner.restart",
    "successor.activate",
    "successor.before_admit_after",
    "successor.reconcile",
];

pub const CLOSED_E3_FAULT_ACTIONS: &[&str] = &[
    "drop_ack",
    "return_unknown",
    "return_conflict",
    "return_stale_owner",
    "crash_owner",
    "restart_owner",
    "corrupt_partial_append",
    "deny_evidence_write",
    "deny_evidence_read",
    "clock_stale",
    "clock_missing_rtt",
    "clock_rewind",
    "advance_clock",
    "borrower_non_idle",
    "borrower_unknown",
    "concurrent_borrower",
    "old_owner_alive",
    "omit_authorization_expiry",
    "admit_early",
    "skip_revalidate",
    "second_external_io",
];

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FaultSpec {
    pub at: String,
    pub action: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FaultConsumption {
    pub sequence: u64,
    pub at: String,
    pub action: String,
}

#[derive(Clone, Debug)]
pub struct FaultController {
    specs: Vec<FaultSpec>,
    next: usize,
    consumptions: Vec<FaultConsumption>,
    error: Option<String>,
}

impl FaultController {
    pub fn new(faults: &[JsonValue]) -> Result<Self, String> {
        let mut specs = Vec::new();
        let mut seen_points = std::collections::BTreeSet::new();
        for (index, fault) in faults.iter().enumerate() {
            let JsonValue::Object(object) = fault else {
                return Err(format!("fault[{index}] is not an object"));
            };
            if object.len() != 3 {
                return Err(format!("fault[{index}] key closure is invalid"));
            }
            let at = match object.get("at") {
                Some(JsonValue::String(value)) => value.clone(),
                _ => return Err(format!("fault[{index}].at is not a string")),
            };
            let action = match object.get("action") {
                Some(JsonValue::String(value)) => value.clone(),
                _ => return Err(format!("fault[{index}].action is not a string")),
            };
            match object.get("args") {
                Some(JsonValue::Object(_)) => {}
                _ => return Err(format!("fault[{index}].args is not an object")),
            }
            if !REQUIRED_E3_INJECTION_POINTS.contains(&at.as_str()) {
                return Err(format!("unknown injection point {at}"));
            }
            if !CLOSED_E3_FAULT_ACTIONS.contains(&action.as_str()) {
                return Err(format!("unknown fault action {action}"));
            }
            if !seen_points.insert(at.clone()) {
                return Err(format!(
                    "repeated fault declaration for injection point {at}"
                ));
            }
            specs.push(FaultSpec { at, action });
        }
        Ok(Self {
            specs,
            next: 0,
            consumptions: Vec::new(),
            error: None,
        })
    }

    pub fn consume(&mut self, at: &str, action: &str) {
        if self.error.is_some() {
            return;
        }
        let Some(expected) = self.specs.get(self.next) else {
            self.error = Some(format!(
                "unexpected consumed fault {at}/{action}: no declaration remains"
            ));
            return;
        };
        if expected.at != at {
            self.error = Some(format!(
                "wrong-order fault consumption: got {at}, expected {}",
                expected.at
            ));
            return;
        }
        if expected.action != action {
            self.error = Some(format!(
                "fault action mismatch at {at}: got {action}, expected {}",
                expected.action
            ));
            return;
        }
        self.next += 1;
        let sequence = self.consumptions.len() as u64 + 1;
        self.consumptions.push(FaultConsumption {
            sequence,
            at: at.to_owned(),
            action: action.to_owned(),
        });
    }

    pub fn verify_complete(&self) -> Result<(), String> {
        if let Some(error) = &self.error {
            return Err(error.clone());
        }
        if self.next != self.specs.len() {
            let remaining = self.specs[self.next..]
                .iter()
                .map(|spec| format!("{}/{}", spec.at, spec.action))
                .collect::<Vec<_>>()
                .join(",");
            return Err(format!("unconsumed required faults: {remaining}"));
        }
        Ok(())
    }

    pub fn consumptions(&self) -> &[FaultConsumption] {
        &self.consumptions
    }

    pub fn declared_len(&self) -> usize {
        self.specs.len()
    }
}

pub fn fake_evidence_append_injection(at: &str) -> Option<EvidenceAppendInjection> {
    match at {
        "evidence.append.after_write_before_fsync" => {
            Some(EvidenceAppendInjection::CrashAfterWriteBeforeFsync)
        }
        "evidence.append.after_fsync_before_ack" => {
            Some(EvidenceAppendInjection::CrashAfterFsyncBeforeAck)
        }
        _ => None,
    }
}

pub fn arm_fake_evidence_append_crash(
    store: &mut FakeEvidenceStore,
    point: EvidenceAppendInjection,
) -> Result<(), String> {
    store
        .inject_next_append_crash(point)
        .map_err(|error| format!("arm {}: {error}", point.as_str()))
}

pub fn consume_fake_evidence_append_crash(
    controller: &mut FaultController,
    store: &FakeEvidenceStore,
    point: EvidenceAppendInjection,
) -> Result<(), String> {
    let trace = store.last_append_stage_trace();
    if trace != Some(point) {
        return Err(format!(
            "injection {} was not consumed at the fake-store stage (trace={trace:?})",
            point.as_str()
        ));
    }
    let declared_at = match point {
        EvidenceAppendInjection::CrashAfterWriteBeforeFsync => {
            "evidence.append.after_write_before_fsync"
        }
        EvidenceAppendInjection::CrashAfterFsyncBeforeAck => {
            "evidence.append.after_fsync_before_ack"
        }
    };
    controller.consume(declared_at, "crash_owner");
    Ok(())
}
