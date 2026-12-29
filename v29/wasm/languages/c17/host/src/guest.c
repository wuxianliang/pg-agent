/* V29 G7-1 C17 host-world admission probe for `pgagent:fiber-host@1.1.0#fiber`.
 *
 * This is NOT the G7-2 reentry matrix. It exists to prove, with a real
 * component artifact, that the host world can be built, that the component
 * resolves to exactly `import invoke`, `import query`, `export step`, and that
 * the canonical `pgagent:component` declaration for the host profile is
 * byte-exact. Business semantics, capability handles and real guest->host->
 * guest calls belong to G7-2/G7-3 and are deliberately absent here.
 *
 * Freestanding wasm32: no libc, no WASI, no allocator beyond the static result
 * area, no dynamic dispatch.
 *
 * Canonical ABI (measured against `wasm-tools 1.264.0`, not guessed):
 *
 *   import invoke: (u64, i32, i32, i32, i32, i32) -> ()   handle, op(p,l),
 *                                                        payload(p,l), retptr
 *   import query:  (u64, i32, i32, i32) -> ()            handle, params(p,l),
 *                                                        retptr
 *   export step:   (i32, i32) -> i32                     input(p,l) -> retptr
 *
 * `result<list<u8>, string>` is returned through a pointer to a 12-byte area:
 * +0 i32 discriminant (0 = ok, 1 = err), +4 i32 payload pointer, +8 i32 length.
 *
 * Probe behaviour (deterministic and side-effect free for every canonical
 * `v29-g7-host-step-input-v1` wrapper, which always starts with a CBOR map
 * header, never with 0x00):
 *
 *   - the ABI-level `err` variant returns `host_probe_admission_only`, so this
 *     probe can never be mistaken for a completed synchronous host step;
 *   - the two host imports are retained by the linker and reachable only on a
 *     non-canonical input whose first byte is 0x00. That path is unreachable
 *     for any admitted request and exists solely so the component genuinely
 *     imports the host world instead of advertising it.
 */

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;

#define COMPONENT_LIMIT 65536u
#define MESSAGE_MAX 64u

/* Host world imports. Module name `$root` is the canonical ABI coordinate for
 * a world-level function import; verified with `wasm-tools component new`. */
__attribute__((import_module("$root"), import_name("invoke")))
extern void host_invoke(u64 handle, u32 op_ptr, u32 op_len, u32 payload_ptr,
                        u32 payload_len, u32 retptr);

__attribute__((import_module("$root"), import_name("query")))
extern void host_query(u64 handle, u32 params_ptr, u32 params_len, u32 retptr);

/* Static result tuple: +0 discriminant, +4 payload pointer, +8 payload length. */
static u32 RESULT[3];
static u8 MESSAGE[MESSAGE_MAX];
static u8 RET_AREA[64];

static u32 message_len(const char *text, u32 cap) {
    u32 n = 0;
    while (n < cap && text[n] != '\0') {
        MESSAGE[n] = (u8)text[n];
        n += 1;
    }
    return n;
}

__attribute__((export_name("cabi_realloc")))
void *cabi_realloc(void *ptr, u32 old_size, u32 old_align, u32 new_size) {
    (void)old_size;
    (void)old_align;
    (void)new_size;
    return ptr;
}

__attribute__((export_name("step")))
u32 step(u32 input_ptr, u32 input_len) {
    /* Unreachable for any admitted host wrapper: a canonical CBOR map starts
     * with 0xa1/0xa2, never 0x00. Keeps both host imports live in the artifact
     * so the resolved surface really carries the two host imports. */
    if (input_len > 0u && ((const u8 *)(unsigned long)input_ptr)[0] == 0x00u) {
        host_invoke(0ull, 0u, 0u, input_ptr, input_len,
                    (u32)(unsigned long)RET_AREA);
        host_query(0ull, input_ptr, input_len, (u32)(unsigned long)RET_AREA);
    }

    RESULT[0] = 1u; /* err */
    RESULT[1] = (u32)(unsigned long)MESSAGE;
    RESULT[2] = message_len("host_probe_admission_only", MESSAGE_MAX);
    return (u32)(unsigned long)RESULT;
}
