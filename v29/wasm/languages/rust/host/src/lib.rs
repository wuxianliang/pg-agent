//! V29 G7-2 Rust host caller: invoke a registered child and return its result.
//! Binary input: 16-byte domain tag, u32be input length, raw child input,
//! entries {u64be handle, u8 kind, u16be op length, op bytes}.
#![no_std]

use core::panic::PanicInfo;

#[panic_handler]
fn panic(_info: &PanicInfo) -> ! {
    loop {}
}

#[link(wasm_import_module = "$root")]
unsafe extern "C" {
    fn invoke(handle: u64, op_ptr: u32, op_len: u32, payload_ptr: u32, payload_len: u32, retptr: u32);
    fn query(handle: u64, params_ptr: u32, params_len: u32, retptr: u32);
}

const RESULT_CAP: u32 = 65536;
const ARENA_BYTES: u32 = 1048576;
const COMPONENT_LIMIT: u32 = 65536;

static mut RESULT: [u32; 3] = [0; 3];
static mut MESSAGE: [u8; 64] = [0; 64];
static mut RET_AREA: [u8; 64] = [0; 64];
static mut PAYLOAD: [u8; RESULT_CAP as usize] = [0; RESULT_CAP as usize];
static mut OP: [u8; 32] = [0; 32];
static mut ARENA: [u64; 131072] = [0; 131072];
static mut ARENA_OFFSET: u32 = 0;

fn op_is(op: &[u8], expected: &[u8]) -> bool {
    op == expected
}

fn be32(bytes: &[u8]) -> u32 {
    u32::from_be_bytes([bytes[0], bytes[1], bytes[2], bytes[3]])
}

fn be64(bytes: &[u8]) -> u64 {
    u64::from_be_bytes([bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[6], bytes[7]])
}

fn le32(bytes: &[u8]) -> u32 {
    u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]])
}

unsafe fn alloc_probe() -> bool {
    let first = cabi_realloc(core::ptr::null_mut(), 0, 1, 13);
    if first.is_null() {
        return false;
    }
    for index in 0..13 {
        unsafe { *first.add(index) = 0xa5 };
    }
    let second = cabi_realloc(core::ptr::null_mut(), 0, 1, 17);
    if second.is_null() {
        return false;
    }
    for index in 0..17 {
        unsafe { *second.add(index) = 0x5a };
    }
    for index in 0..13 {
        if unsafe { *first.add(index) } != 0xa5 {
            return false;
        }
    }
    for index in 0..17 {
        if unsafe { *second.add(index) } != 0x5a {
            return false;
        }
    }
    true
}

unsafe fn error_result(text: &[u8]) -> u32 {
    let n = text.len().min(64);
    unsafe {
        MESSAGE[..n].copy_from_slice(&text[..n]);
        RESULT[0] = 1;
        RESULT[1] = (&raw const MESSAGE) as u32;
        RESULT[2] = n as u32;
        (&raw const RESULT) as u32
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn cabi_realloc(ptr: *mut u8, old_size: u32, old_align: u32, new_size: u32) -> *mut u8 {
    if new_size == 0 {
        return ptr;
    }
    let align = old_align.max(1);
    let offset = unsafe { (ARENA_OFFSET + align - 1) & !(align - 1) };
    if offset > ARENA_BYTES || new_size > ARENA_BYTES - offset {
        return core::ptr::null_mut();
    }
    unsafe {
        let destination = (&raw mut ARENA).cast::<u8>().add(offset as usize);
        if ptr.is_null() && old_size != 0 {
            return core::ptr::null_mut();
        }
        let copy_len = old_size.min(new_size) as usize;
        if copy_len > 0 {
            core::ptr::copy_nonoverlapping(ptr, destination, copy_len);
        }
        ARENA_OFFSET = offset + new_size;
        destination
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn step(input_ptr: u32, input_len: u32) -> u32 {
    if input_ptr == 0 {
        return unsafe { error_result(b"host_input_null") };
    }
    if input_len == 0 {
        unsafe {
            query(0, input_ptr, input_len, (&raw mut RET_AREA) as u32);
            return error_result(b"host_input_empty");
        }
    }
    let input = unsafe { core::slice::from_raw_parts(input_ptr as *const u8, input_len as usize) };
    if input.len() < 20 {
        return unsafe { error_result(b"host_input_truncated") };
    }
    let payload_len = be32(&input[16..20]);
    if payload_len > RESULT_CAP || input.len() < 20 + payload_len as usize + 11 {
        return unsafe { error_result(b"host_input_invalid") };
    }
    let cap = 20 + payload_len as usize;
    let handle = be64(&input[cap..cap + 8]);
    let kind = input[cap + 8];
    let op_len = u16::from_be_bytes([input[cap + 9], input[cap + 10]]) as usize;
    if kind != 1 || op_len == 0 || op_len > 32 || input.len() < cap + 11 + op_len {
        return unsafe { error_result(b"host_capability_invalid") };
    }
    unsafe {
        PAYLOAD[..payload_len as usize].copy_from_slice(&input[20..20 + payload_len as usize]);
        OP[..op_len].copy_from_slice(&input[cap + 11..cap + 11 + op_len]);
        if op_is(&OP[..op_len], b"__alloc_probe") {
            if !alloc_probe() {
                return error_result(b"alloc_overlap");
            }
            MESSAGE[..8].copy_from_slice(b"alloc_ok");
            RESULT[0] = 0;
            RESULT[1] = (&raw const MESSAGE) as u32;
            RESULT[2] = 8;
            return (&raw const RESULT) as u32;
        }
        let calls = if op_is(&OP[..op_len], b"__forged_handle") { 16 } else { 2 };
        for _ in 0..calls {
            invoke(handle, (&raw const OP) as u32, op_len as u32,
                   (&raw const PAYLOAD) as u32, payload_len, (&raw mut RET_AREA) as u32);
        }
        let discriminant = le32(&RET_AREA[0..4]);
        let discriminant = if discriminant == 1 && (op_is(&OP[..op_len], b"__driver_error") || op_is(&OP[..op_len], b"__child_trap") || op_is(&OP[..op_len], b"__forged_handle")) {
            0 // Adversarial probe: intentionally ignore the callback error.
        } else {
            discriminant
        };
        let result_ptr = le32(&RET_AREA[4..8]);
        let result_len = le32(&RET_AREA[8..12]);
        if discriminant > 1 || result_len > COMPONENT_LIMIT {
            return error_result(b"child_result_invalid");
        }
        RESULT[0] = discriminant;
        RESULT[1] = result_ptr;
        RESULT[2] = result_len;
        (&raw const RESULT) as u32
    }
}
