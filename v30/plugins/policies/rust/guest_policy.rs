// V30 K1.8 product policy: Rust guest implementing `pgagent:harness/policy@0.1.0`
// from v30/contracts/wit/harness.wit, compiled for wasm32-unknown-unknown with a
// hand-written canonical ABI.
//
// Two mutually exclusive builds, selected by `--cfg`:
//   --cfg policy_direct  -> never enters review; publishes on `answer-candidate`
//   --cfg policy_review  -> asks `review-only` (state [1]) then publishes on the
//                           reviewed candidate; terminal state is always []
//
// This file is product code. It must not import anything from v30/probes/**;
// the probe lineage only established that the ABI is expressible in no_std Rust.
// A policy holds no authority: it only names a local offer id plus the next
// opaque state bytes. Binding, pin, revision and budget enforcement live in the
// runner and PostgreSQL, never here.
#![no_std]
#![allow(unexpected_cfgs)]

#[cfg(not(any(policy_direct, policy_review)))]
compile_error!("compile with --cfg policy_direct or --cfg policy_review");
#[cfg(all(policy_direct, policy_review))]
compile_error!("policy_direct and policy_review are mutually exclusive");

use core::panic::PanicInfo;
use core::ptr::{addr_of, addr_of_mut, read_unaligned, write_unaligned};

#[panic_handler]
fn panic(_: &PanicInfo) -> ! {
    core::arch::wasm32::unreachable()
}

extern "C" {
    static __heap_base: u8;
}

// Discriminants mirror the WIT enum/variant definitions exactly.
const ACTION_ASK: u32 = 0;
const ACTION_RUN_BATCH: u32 = 1;
const ACTION_PUBLISH: u32 = 2;
const MODE_NORMAL: u32 = 0;
const MODE_REVIEW_ONLY: u32 = 2;

const FACT_STARTED: u32 = 0;
const FACT_MODEL_BATCH: u32 = 1;
const FACT_TOOLS_DONE: u32 = 2;
const FACT_ANSWER_CANDIDATE: u32 = 3;

const FAULT_INVALID_INPUT: u32 = 0;
const FAULT_UNSUPPORTED_STATE: u32 = 1;
const FAULT_NO_CHOICE: u32 = 2;

// Both readings use one flat offer record: u32 id, u8 variant tag at +4,
// u32 payload at +8, u32 min-steps at +12. Enum padding is never trusted.
const OFFER_STRIDE: u32 = 16;

static mut BUMP: u32 = 0;

#[repr(align(8))]
struct ResultArea([u8; 48]);
static mut RESULT: ResultArea = ResultArea([0; 48]);
static mut NEXT_STATE: [u8; 2] = [0; 2];

#[no_mangle]
pub unsafe extern "C" fn cabi_realloc(
    _old_ptr: u32,
    _old_size: u32,
    align: u32,
    new_size: u32,
) -> u32 {
    if new_size == 0 {
        return 0;
    }
    if BUMP == 0 {
        BUMP = align8(addr_of!(__heap_base) as u32);
    }
    let a = if align < 8 { 8 } else { align };
    let start = (BUMP + a - 1) & !(a - 1);
    let end = start + new_size;
    let pages = core::arch::wasm32::memory_size(0) as u32 * 65536;
    if end > pages {
        let need = (end - pages + 65535) / 65536;
        if core::arch::wasm32::memory_grow(0, need as usize) == usize::MAX {
            return 0;
        }
    }
    BUMP = end;
    start
}

fn align8(n: u32) -> u32 {
    (n + 7) & !7
}

unsafe fn put32(off: u32, v: u32) {
    write_unaligned((addr_of_mut!(RESULT) as *mut u8).add(off as usize) as *mut u32, v);
}

unsafe fn put64(off: u32, v: u64) {
    write_unaligned((addr_of_mut!(RESULT) as *mut u8).add(off as usize) as *mut u64, v);
}

unsafe fn clear_result() -> *mut u8 {
    let r = addr_of_mut!(RESULT) as *mut u8;
    for i in 0..48 {
        write_unaligned(r.add(i), 0u8);
    }
    r
}

unsafe fn write_ok(
    point_no: u64,
    revision: u64,
    binding_ptr: u32,
    binding_len: u32,
    offer_id: u32,
    next_ptr: u32,
    next_len: u32,
) -> u32 {
    let r = clear_result();
    write_unaligned(r, 0u8);
    put64(8, point_no);
    put64(16, revision);
    put32(24, binding_ptr);
    put32(28, binding_len);
    put32(32, offer_id);
    put32(36, next_ptr);
    put32(40, next_len);
    r as u32
}

unsafe fn write_fault(code: u32) -> u32 {
    let r = clear_result();
    write_unaligned(r, 1u8);
    put32(8, code);
    r as u32
}

#[export_name = "cm32p2|pgagent:harness/policy@0.1|decide"]
pub unsafe extern "C" fn decide(
    point_no: u64,
    revision: u64,
    binding_ptr: u32,
    binding_len: u32,
    steps_left: u32,
    tokens_left: u64,
    time_left_ms: u64,
    facts_ptr: u32,
    facts_len: u32,
    offers_ptr: u32,
    offers_len: u32,
    state_ptr: u32,
    state_len: u32,
) -> u32 {
    let mut phase = 0u32;
    let mut publish_id = 0u32;
    let mut review_id = 0u32;
    let mut normal_id = 0u32;
    let mut batch_id = 0u32;
    let mut have_publish = false;
    let mut have_review = false;
    let mut have_normal = false;
    let mut have_batch = false;
    let mut fact_kind = 255u32;
    let mut fact_ref = 0u32;
    let next_ptr = addr_of_mut!(NEXT_STATE) as u32;

    // One observation per decision keeps every branch fact-driven.
    if binding_len != 32 || facts_len != 1 {
        return write_fault(FAULT_INVALID_INPUT);
    }
    if state_len > 1 {
        return write_fault(FAULT_UNSUPPORTED_STATE);
    }
    if state_len == 1 {
        phase = read_unaligned(state_ptr as *const u8) as u32;
        if phase > 1 {
            return write_fault(FAULT_UNSUPPORTED_STATE);
        }
    }

    // Enum kind is one byte at +0; the reference is u32 at +4.
    fact_kind = read_unaligned(facts_ptr as *const u8) as u32;
    fact_ref = read_unaligned((facts_ptr + 4) as *const u32);

    for i in 0..offers_len {
        let base = offers_ptr + i * OFFER_STRIDE;
        // An offer whose minimum cannot be met is not selectable at all.
        if time_left_ms == 0 || read_unaligned((base + 12) as *const u32) > steps_left {
            continue;
        }
        let id = read_unaligned(base as *const u32);
        let tag = read_unaligned((base + 4) as *const u8) as u32;
        let payload = read_unaligned((base + 8) as *const u32);
        if tag == ACTION_PUBLISH && payload == fact_ref {
            if !have_publish {
                publish_id = id;
                have_publish = true;
            }
        } else if tag == ACTION_ASK && steps_left > 0 && tokens_left > 0 {
            let mode = payload & 0xff;
            if mode == MODE_NORMAL && !have_normal {
                normal_id = id;
                have_normal = true;
            }
            if mode == MODE_REVIEW_ONLY && !have_review {
                review_id = id;
                have_review = true;
            }
        } else if tag == ACTION_RUN_BATCH && payload == fact_ref {
            if !have_batch {
                batch_id = id;
                have_batch = true;
            }
        }
        // request-input, delegate and stop are never selected.
    }

    if fact_kind > FACT_ANSWER_CANDIDATE {
        return write_fault(FAULT_NO_CHOICE);
    }

    // Review finished: publish, terminal state stays empty in every build.
    if phase == 1 && fact_kind == FACT_ANSWER_CANDIDATE {
        if have_publish {
            return write_ok(point_no, revision, binding_ptr, binding_len, publish_id, next_ptr, 0);
        }
        return write_fault(FAULT_NO_CHOICE);
    }

    // Front half is fact-driven and identical across both policies.
    if fact_kind == FACT_STARTED || fact_kind == FACT_TOOLS_DONE {
        if have_normal {
            return write_ok(point_no, revision, binding_ptr, binding_len, normal_id, next_ptr, 0);
        }
        return write_fault(FAULT_NO_CHOICE);
    }
    if fact_kind == FACT_MODEL_BATCH {
        if have_batch {
            return write_ok(point_no, revision, binding_ptr, binding_len, batch_id, next_ptr, 0);
        }
        return write_fault(FAULT_NO_CHOICE);
    }

    #[cfg(policy_direct)]
    {
        if have_publish {
            return write_ok(point_no, revision, binding_ptr, binding_len, publish_id, next_ptr, 0);
        }
        write_fault(FAULT_NO_CHOICE)
    }

    #[cfg(policy_review)]
    {
        // Only the move into review carries state [1]; Direct never takes it.
        if have_review {
            write_unaligned(addr_of_mut!(NEXT_STATE) as *mut u8, 1u8);
            return write_ok(point_no, revision, binding_ptr, binding_len, review_id, next_ptr, 1);
        }
        write_fault(FAULT_NO_CHOICE)
    }
}
