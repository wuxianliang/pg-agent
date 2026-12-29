//! V29 G7-1 Rust host-world admission probe for
//! `pgagent:fiber-host@1.1.0#fiber`.
//!
//! This is **not** the G7-2 reentry matrix. It exists so a second, independent
//! language tree produces a real component that resolves to exactly
//! `import invoke`, `import query`, `export step` under the host profile, and
//! carries a byte-exact canonical `pgagent:component` declaration.
//!
//! Canonical ABI actually used (measured with `wasm-tools 1.264.0`):
//!
//! ```text
//! import invoke: ($root "invoke") (u64, i32, i32, i32, i32, i32) -> ()
//! import query:  ($root "query")  (u64, i32, i32, i32) -> ()
//! export step:                    (i32, i32) -> i32
//! ```
//!
//! `result<list<u8>, string>` travels through a 12-byte area:
//! `+0` i32 discriminant (0 = ok, 1 = err), `+4` i32 payload pointer,
//! `+8` i32 payload length. `step` returns a pointer to that area.
//!
//! Probe behaviour: every canonical `v29-g7-host-step-input-v1` wrapper gets
//! the ABI-level `err` variant `host_probe_admission_only`. An admission probe
//! must never look like a finished synchronous host step.

#![no_std]

use core::panic::PanicInfo;

#[panic_handler]
fn panic(_info: &PanicInfo) -> ! {
    loop {}
}

/// Host world imports. Module name `$root` is the canonical ABI coordinate for
/// a world-level function import.
#[link(wasm_import_module = "$root")]
unsafe extern "C" {
    fn invoke(handle: u64, op_ptr: u32, op_len: u32, payload_ptr: u32, payload_len: u32, retptr: u32);
    fn query(handle: u64, params_ptr: u32, params_len: u32, retptr: u32);
}

const MESSAGE: &[u8] = b"host_probe_admission_only";

/// Static result tuple: discriminant, payload pointer, payload length.
static mut RESULT: [u32; 3] = [0; 3];
static mut RET_AREA: [u8; 64] = [0; 64];

#[unsafe(no_mangle)]
pub extern "C" fn cabi_realloc(ptr: *mut u8, old_size: u32, old_align: u32, new_size: u32) -> *mut u8 {
    let _ = (old_size, old_align, new_size);
    ptr
}

#[unsafe(no_mangle)]
pub extern "C" fn step(input_ptr: u32, input_len: u32) -> u32 {
    // Unreachable for any admitted wrapper: a canonical CBOR map starts with
    // 0xa1/0xa2, never 0x00. The branch keeps both host imports referenced so
    // the linker cannot garbage-collect them; without it the component would
    // resolve to a world with no imports.
    if input_len > 0 {
        let first = unsafe { *(input_ptr as *const u8) };
        if first == 0x00 {
            let ret = (&raw mut RET_AREA) as u32;
            unsafe {
                invoke(0, 0, 0, input_ptr, input_len, ret);
                query(0, input_ptr, input_len, ret);
            }
        }
    }
    unsafe {
        let message = MESSAGE.as_ptr() as u32;
        RESULT[0] = 1; // err
        RESULT[1] = message;
        RESULT[2] = MESSAGE.len() as u32;
        (&raw const RESULT) as u32
    }
}
