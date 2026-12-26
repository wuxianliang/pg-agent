//! Hard ceilings from plan §5.8.
//!
//! Fuel is the instruction budget. Memory, table elements, input bytes, output
//! bytes, and depth use the ceilings below. Epoch interruption is configured by
//! the runtime and is not a hard wall-clock ceiling. This module does not
//! install a compilation interrupt.

use wasmtime::ResourceLimiter;

pub const FUEL_CEILING: u64 = 1_000_000_000;
pub const MEMORY_CEILING: u64 = 16 * 1024 * 1024;
pub const TABLE_CEILING: u64 = 1024;
pub const BYTE_CEILING: u64 = 1024 * 1024;
pub const DEPTH_CEILING: u64 = 1;
pub const COMPONENT_LIMIT: usize = 65_536;

#[derive(Clone, Copy)]
pub struct Budget {
    pub fuel: u64,
    pub memory_bytes: u64,
    pub table_elements: u64,
    pub input_bytes: u64,
    pub output_bytes: u64,
    pub depth: u64,
}

pub struct GuestLimiter {
    memory_bytes: usize,
    table_elements: usize,
}

impl GuestLimiter {
    pub fn new(memory_bytes: u64, table_elements: u64) -> Self {
        Self {
            memory_bytes: usize::try_from(memory_bytes).unwrap_or(0),
            table_elements: usize::try_from(table_elements).unwrap_or(0),
        }
    }
}

impl ResourceLimiter for GuestLimiter {
    fn memory_growing(
        &mut self,
        _current: usize,
        desired: usize,
        _maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        Ok(desired <= self.memory_bytes)
    }

    fn table_growing(
        &mut self,
        _current: usize,
        desired: usize,
        _maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        Ok(desired <= self.table_elements)
    }
}
