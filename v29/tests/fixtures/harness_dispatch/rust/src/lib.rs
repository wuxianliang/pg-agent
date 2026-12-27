// V29 G5H-R1-FIX-02 cross-language dispatch fixture (test-only), Rust.
//
//! Zero-import core guest for `pgagent:fiber-core@1.0.0#fiber`, dependency free.
//!
//! `step(input) = Ok(harness-response-v1{ok, output})` where the response
//! `output` is the canonical S1 business JSON document
//! `{"output":{"value":1},"status":"ok","usage":null}` (49 bytes). The Host
//! business decoder accepts it unchanged, so this lane is a real `succeeded`
//! dispatch (never `output_schema_mismatch`).
//!
//! Why dependency free: the H2a Rust lane guest required a 30-crate vendored
//! `wit-bindgen` tree plus the `wasm32-wasip2` target, neither of which is a
//! committable repository asset. This crate is `#![no_std]`, has no
//! dependencies and no network requirement, and is built for
//! `wasm32-unknown-unknown`; the committed contract WIT is embedded into the
//! produced component by `wasm-tools component embed/new`, exactly like the
//! C17 lane, so the canonical ABI surface is validated by the same tool.
//!
//! Build entry: `v29/tests/fixtures/harness_dispatch/build.py` (cargo ->
//! wasm-tools component embed/new -> `pgagent:component` declaration section).
//! This source is committed; no generated binary or cargo cache is.
//!
//! The canonical ABI result tuple for `result<list<u8>, string>` is:
//!   +0 i32 discriminant (0 = ok, 1 = err)
//!   +4 i32 payload pointer
//!   +8 i32 payload length

#![no_std]

use core::panic::PanicInfo;

/// Enough for the fixture response while staying far below the G5 16 MiB
/// memory ceiling.
const HEAP_CAP: usize = 2 * 1024 * 1024 + 4096;

static mut HEAP: [u8; HEAP_CAP] = [0; HEAP_CAP];
static mut HEAP_USED: usize = 0;
static mut RESULT: [u32; 3] = [0; 3];

/// Canonical S1 business output (49 bytes).
const BUSINESS: [u8; 49] = [
    0x7b, 0x22, 0x6f, 0x75, 0x74, 0x70, 0x75, 0x74, 0x22, 0x3a, 0x7b, 0x22, 0x76, 0x61, 0x6c, 0x75,
    0x65, 0x22, 0x3a, 0x31, 0x7d, 0x2c, 0x22, 0x73, 0x74, 0x61, 0x74, 0x75, 0x73, 0x22, 0x3a, 0x22,
    0x6f, 0x6b, 0x22, 0x2c, 0x22, 0x75, 0x73, 0x61, 0x67, 0x65, 0x22, 0x3a, 0x6e, 0x75, 0x6c, 0x6c,
    0x7d,
];

/// Canonical CBOR `{v: 1, output: BUSINESS, disposition: "ok"}` (77 bytes).
const RESPONSE: [u8; 77] = [
    0xa3, 0x61, 0x76, 0x01, 0x66, 0x6f, 0x75, 0x74, 0x70, 0x75, 0x74, 0x58, 0x31, 0x7b, 0x22, 0x6f,
    0x75, 0x74, 0x70, 0x75, 0x74, 0x22, 0x3a, 0x7b, 0x22, 0x76, 0x61, 0x6c, 0x75, 0x65, 0x22, 0x3a,
    0x31, 0x7d, 0x2c, 0x22, 0x73, 0x74, 0x61, 0x74, 0x75, 0x73, 0x22, 0x3a, 0x22, 0x6f, 0x6b, 0x22,
    0x2c, 0x22, 0x75, 0x73, 0x61, 0x67, 0x65, 0x22, 0x3a, 0x6e, 0x75, 0x6c, 0x6c, 0x7d, 0x6b, 0x64,
    0x69, 0x73, 0x70, 0x6f, 0x73, 0x69, 0x74, 0x69, 0x6f, 0x6e, 0x62, 0x6f, 0x6b,
];

const _: () = assert!(BUSINESS.len() == 49);
const _: () = assert!(RESPONSE.len() == 77);

#[panic_handler]
fn panic(_info: &PanicInfo<'_>) -> ! {
    core::arch::wasm32::unreachable()
}

unsafe fn heap_ptr(offset: usize) -> *mut u8 {
    (core::ptr::addr_of_mut!(HEAP) as *mut u8).add(offset)
}

#[no_mangle]
pub unsafe extern "C" fn cabi_realloc(
    old_ptr: *mut u8,
    old_len: usize,
    align: usize,
    new_len: usize,
) -> *mut u8 {
    let _ = (old_ptr, old_len);
    let align = if align == 0 { 1 } else { align };
    let used = core::ptr::read_volatile(core::ptr::addr_of!(HEAP_USED));
    let aligned = match used.checked_add(align - 1) {
        Some(value) => value & !(align - 1),
        None => core::arch::wasm32::unreachable(),
    };
    if new_len > HEAP_CAP || aligned > HEAP_CAP - new_len {
        core::arch::wasm32::unreachable();
    }
    core::ptr::write_volatile(core::ptr::addr_of_mut!(HEAP_USED), aligned + new_len);
    heap_ptr(aligned)
}

#[no_mangle]
pub unsafe extern "C" fn step(in_ptr: u32, in_len: u32) -> u32 {
    let _ = (in_ptr, in_len);
    let out = cabi_realloc(core::ptr::null_mut(), 0, 1, RESPONSE.len());
    let mut index = 0;
    while index < RESPONSE.len() {
        core::ptr::write_volatile(out.add(index), RESPONSE[index]);
        index += 1;
    }
    let area = core::ptr::addr_of_mut!(RESULT) as *mut u32;
    core::ptr::write_volatile(area, 0);
    core::ptr::write_volatile(area.add(1), out as u32);
    core::ptr::write_volatile(area.add(2), RESPONSE.len() as u32);
    area as u32
}
