/* V29 G5H-R1-FIX-02 cross-language dispatch fixture (test-only), C17.
 *
 * Zero-import core guest for `pgagent:fiber-core@1.0.0#fiber`.
 * Freestanding wasm32: no libc, no WASI, no host imports.
 *
 * Variant `unknown`: `step(input) = Ok(harness-response-v1{unknown})`.
 *
 * The guest reports the S1 uncertainty disposition:
 * canonical CBOR `{v: 1, error: {code: "outcome_unknown", detail: ...},
 * disposition: "unknown"}`. G5 executes the guest and records an `ok` receipt
 * (G5 has no `unknown` disposition of its own); the Host must commit
 * `send_uncertain` / semantics `harness.unknown` / effect status `unknown`.
 * This is the real harness-protocol unknown, never a renamed `failed`.
 *
 * The canonical ABI result tuple for `result<list<u8>, string>` is:
 *   +0 i32 discriminant (0 = ok, 1 = err)
 *   +4 i32 payload pointer
 *   +8 i32 payload length
 *
 * Build entry: `v29/tests/fixtures/harness_dispatch/build.py` (clang core ->
 * wasm-tools component embed/new -> `pgagent:component` declaration section).
 * This source is committed; no generated binary is.
 */

typedef unsigned char u8;
typedef unsigned int u32;

/* Enough for the fixture responses while staying well below the G5 16 MiB
 * memory ceiling. */
#define HEAP_CAP (2u * 1024u * 1024u + 4096u)

static volatile u8 heap[HEAP_CAP];
static u32 heap_used;
static u32 result_area[3];

static void trap(void) { __builtin_trap(); }

__attribute__((export_name("cabi_realloc")))
u32 cabi_realloc(u32 old_ptr, u32 old_size, u32 align, u32 new_size) {
    (void)old_ptr;
    (void)old_size;
    if (align == 0u) align = 1u;
    u32 p = (heap_used + align - 1u) & ~(align - 1u);
    if (new_size > HEAP_CAP || p > HEAP_CAP - new_size) trap();
    heap_used = p + new_size;
    return (u32)(unsigned long)(heap + p);
}

static u32 copy_out(const u8 *bytes, u32 len) {
    u32 out_ptr = cabi_realloc(0u, 0u, 1u, len);
    volatile u8 *dst = (volatile u8 *)(unsigned long)out_ptr;
    for (u32 i = 0u; i < len; i++) dst[i] = bytes[i];
    return out_ptr;
}

static u32 reply_ok(const u8 *bytes, u32 len) {
    result_area[0] = 0u;
    result_area[1] = copy_out(bytes, len);
    result_area[2] = len;
    return (u32)(unsigned long)result_area;
}

static u32 reply_err(const u8 *bytes, u32 len) {
    result_area[0] = 1u;
    result_area[1] = copy_out(bytes, len);
    result_area[2] = len;
    return (u32)(unsigned long)result_area;
}

static const u8 RESPONSE[103] = {
    0xa3, 0x61, 0x76, 0x01, 0x65, 0x65, 0x72, 0x72, 0x6f, 0x72, 0xa2, 0x64,
    0x63, 0x6f, 0x64, 0x65, 0x6f, 0x6f, 0x75, 0x74, 0x63, 0x6f, 0x6d, 0x65,
    0x5f, 0x75, 0x6e, 0x6b, 0x6e, 0x6f, 0x77, 0x6e, 0x66, 0x64, 0x65, 0x74,
    0x61, 0x69, 0x6c, 0x78, 0x2a, 0x67, 0x75, 0x65, 0x73, 0x74, 0x20, 0x73,
    0x74, 0x65, 0x70, 0x20, 0x6f, 0x75, 0x74, 0x63, 0x6f, 0x6d, 0x65, 0x20,
    0x63, 0x6f, 0x75, 0x6c, 0x64, 0x20, 0x6e, 0x6f, 0x74, 0x20, 0x62, 0x65,
    0x20, 0x64, 0x65, 0x74, 0x65, 0x72, 0x6d, 0x69, 0x6e, 0x65, 0x64, 0x6b,
    0x64, 0x69, 0x73, 0x70, 0x6f, 0x73, 0x69, 0x74, 0x69, 0x6f, 0x6e, 0x67,
    0x75, 0x6e, 0x6b, 0x6e, 0x6f, 0x77, 0x6e,
};

__attribute__((export_name("step")))
u32 step(u32 in_ptr, u32 in_len) {
    (void)in_ptr;
    (void)in_len;
    return reply_ok(RESPONSE, 103u);
}
