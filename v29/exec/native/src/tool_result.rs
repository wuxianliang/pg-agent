//! Tool-result buffering, promotion and recovery.
//!
//! A tool result is buffered locally, promoted to durable evidence once, and only
//! then made visible. Recovery re-reads the buffer instead of re-running the tool: a
//! tool result is never produced twice for the same execution.

use std::collections::BTreeMap;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Promotion {
    /// Buffered but not yet durable.
    Buffered,
    /// Durable and visible.
    Promoted,
    /// A promotion was attempted twice; the second is refused.
    AlreadyPromoted,
}

/// The result buffer for one execution attempt.
#[derive(Debug, Default)]
pub struct ToolResultBuffer {
    pending: BTreeMap<(String, u32), Vec<u8>>,
    promoted: BTreeMap<(String, u32), Vec<u8>>,
}

impl ToolResultBuffer {
    pub fn new() -> Self {
        ToolResultBuffer::default()
    }

    /// Buffer a result. Buffering the same key twice keeps the first payload, which is
    /// what makes recovery idempotent.
    pub fn buffer(&mut self, execution_id: &str, attempt: u32, payload: Vec<u8>) {
        self.pending
            .entry((execution_id.to_string(), attempt))
            .or_insert(payload);
    }

    /// Promote a buffered result. The state machine is the whole contract: only a
    /// buffered result can be promoted, and only once.
    pub fn promote(&mut self, execution_id: &str, attempt: u32) -> Promotion {
        let key = (execution_id.to_string(), attempt);
        if self.promoted.contains_key(&key) {
            return Promotion::AlreadyPromoted;
        }
        match self.pending.get(&key) {
            Some(payload) => {
                let payload = payload.clone();
                self.promoted.insert(key, payload);
                Promotion::Promoted
            }
            None => Promotion::Buffered,
        }
    }

    /// Recovery: what a restart can still see, without re-running anything.
    pub fn recover(&self, execution_id: &str, attempt: u32) -> Option<&Vec<u8>> {
        let key = (execution_id.to_string(), attempt);
        self.promoted.get(&key).or_else(|| self.pending.get(&key))
    }

    pub fn pending_len(&self) -> usize {
        self.pending.len()
    }

    pub fn promoted_len(&self) -> usize {
        self.promoted.len()
    }
}
