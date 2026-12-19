//! Cross-checks the transported idle guard against the runtime's own view.
//!
//! The transport already refuses external IO while a transaction is open. This module
//! adds the second half of I-G3-08: the runtime records the transition so a test can
//! prove the guard actually fired rather than merely being present.

#[derive(Debug, Default)]
pub struct IdleLog {
    refusals: u32,
    admissions: u32,
}

impl IdleLog {
    pub fn new() -> Self {
        IdleLog::default()
    }

    pub fn record_refusal(&mut self) {
        self.refusals += 1;
    }

    pub fn record_admission(&mut self) {
        self.admissions += 1;
    }

    pub fn refusals(&self) -> u32 {
        self.refusals
    }

    pub fn admissions(&self) -> u32 {
        self.admissions
    }

    /// An external action is admitted only when the guard reported idle.
    pub fn decide(&mut self, idle: bool) -> bool {
        if idle {
            self.admissions += 1;
            true
        } else {
            self.refusals += 1;
            false
        }
    }
}
