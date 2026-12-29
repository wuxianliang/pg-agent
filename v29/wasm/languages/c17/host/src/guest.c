/* V29 G7-2 C17 host caller: invoke one registered child and return its result.
 *
 * The host-step wrapper is a closed binary protocol:
 *   16-byte domain tag, u32be input length, raw child input,
 *   then entries {u64be handle, u8 kind, u16be op length, op bytes}.
 * The result<list<u8>, string> tuple is returned through the canonical ABI
 * 12-byte area (+0 discriminant, +4 payload pointer, +8 payload length).
 * No WASI, allocator, query execution or external dispatch is present.
 */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;

#define COMPONENT_LIMIT 65536u
#define MESSAGE_MAX 64u
#define RESULT_CAP 65536u
#define ARENA_BYTES 1048576u

__attribute__((import_module("$root"), import_name("invoke")))
extern void host_invoke(u64 handle, u32 op_ptr, u32 op_len, u32 payload_ptr,
                        u32 payload_len, u32 retptr);

__attribute__((import_module("$root"), import_name("query")))
extern void host_query(u64 handle, u32 params_ptr, u32 params_len, u32 retptr);

static u32 RESULT[3];
static u8 MESSAGE[MESSAGE_MAX];
static u8 RET_AREA[64];
static u8 PAYLOAD[RESULT_CAP];
static u8 OP[32];
static u64 ARENA[131072];
static u32 ARENA_OFFSET;

static u32 be32(const u8 *p) {
    return ((u32)p[0] << 24) | ((u32)p[1] << 16) | ((u32)p[2] << 8) | (u32)p[3];
}

static u64 be64(const u8 *p) {
    return ((u64)be32(p) << 32) | (u64)be32(p + 4);
}

static u32 le32(const u8 *p) {
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

static u32 op_is(const u8 *op, u32 op_len, const char *expected) {
    u32 index = 0u;
    while (index < op_len && expected[index] != '\0') {
        if (op[index] != (u8)expected[index]) {
            return 0u;
        }
        index += 1u;
    }
    return index == op_len && expected[index] == '\0';
}

static u32 message_len(const char *text) {
    u32 n = 0;
    while (n < MESSAGE_MAX && text[n] != '\0') {
        MESSAGE[n] = (u8)text[n];
        n += 1;
    }
    return n;
}

void *cabi_realloc(void *ptr, u32 old_size, u32 old_align, u32 new_size);

static u32 alloc_probe(void) {
    u8 *first = (u8 *)cabi_realloc((void *)0, 0u, 1u, 13u);
    u8 *second;
    if (first == (void *)0) {
        return 1u;
    }
    for (u32 index = 0u; index < 13u; index++) {
        first[index] = 0xa5u;
    }
    second = (u8 *)cabi_realloc((void *)0, 0u, 1u, 17u);
    if (second == (void *)0) {
        return 1u;
    }
    for (u32 index = 0u; index < 17u; index++) {
        second[index] = 0x5au;
    }
    for (u32 index = 0u; index < 13u; index++) {
        if (first[index] != 0xa5u) {
            return 1u;
        }
    }
    for (u32 index = 0u; index < 17u; index++) {
        if (second[index] != 0x5au) {
            return 1u;
        }
    }
    return 0u;
}

static u32 error_result(const char *text) {
    RESULT[0] = 1u;
    RESULT[1] = (u32)(unsigned long)MESSAGE;
    RESULT[2] = message_len(text);
    return (u32)(unsigned long)RESULT;
}

__attribute__((export_name("cabi_realloc")))
void *cabi_realloc(void *ptr, u32 old_size, u32 old_align, u32 new_size) {
    if (new_size == 0u) {
        return ptr;
    }
    u32 align = old_align == 0u ? 1u : old_align;
    u32 offset = (ARENA_OFFSET + align - 1u) & ~(align - 1u);
    if (offset > ARENA_BYTES || new_size > ARENA_BYTES - offset) {
        return (void *)0;
    }
    u8 *destination = (u8 *)ARENA + offset;
    if (ptr == (void *)0 && old_size != 0u) {
        return (void *)0;
    }
    u32 copy_len = old_size < new_size ? old_size : new_size;
    for (u32 index = 0u; index < copy_len; index++) {
        destination[index] = ((const u8 *)ptr)[index];
    }
    ARENA_OFFSET = offset + new_size;
    return destination;
}

__attribute__((export_name("step")))
u32 step(u32 input_ptr, u32 input_len) {
    if (input_ptr == 0u) {
        return error_result("host_input_null");
    }
    const u8 *input = (const u8 *)(unsigned long)input_ptr;
    if (input_len == 0u) {
        /* Keep query in the resolved surface; no admitted request reaches here. */
        host_query(0ull, input_ptr, input_len, (u32)(unsigned long)RET_AREA);
        return error_result("host_input_empty");
    }
    if (input_len < 20u) {
        return error_result("host_input_truncated");
    }
    u32 payload_len = be32(input + 16);
    if (payload_len > RESULT_CAP || input_len < 20u + payload_len + 11u) {
        return error_result("host_input_invalid");
    }
    const u8 *cap = input + 20u + payload_len;
    u64 handle = be64(cap);
    u32 kind = (u32)cap[8];
    u32 op_len = ((u32)cap[9] << 8) | (u32)cap[10];
    if (kind != 1u || op_len == 0u || op_len > 32u || input_len < 20u + payload_len + 11u + op_len) {
        return error_result("host_capability_invalid");
    }
    u32 copy_index;
    for (copy_index = 0u; copy_index < payload_len; copy_index++) {
        PAYLOAD[copy_index] = input[20u + copy_index];
    }
    for (copy_index = 0u; copy_index < op_len; copy_index++) {
        OP[copy_index] = cap[11u + copy_index];
    }
    if (op_is(OP, op_len, "__alloc_probe")) {
        if (alloc_probe() != 0u) {
            return error_result("alloc_overlap");
        }
        RESULT[0] = 0u;
        RESULT[1] = (u32)(unsigned long)MESSAGE;
        RESULT[2] = message_len("alloc_ok");
        return (u32)(unsigned long)RESULT;
    }
    u32 calls = op_is(OP, op_len, "__forged_handle") ? 16u : 2u;
    for (u32 call_index = 0u; call_index < calls; call_index++) {
        host_invoke(handle, (u32)(unsigned long)OP, op_len,
                    (u32)(unsigned long)PAYLOAD, payload_len,
                    (u32)(unsigned long)RET_AREA);
    }
    u32 discriminant = le32(RET_AREA);
    if (discriminant == 1u && (op_is(OP, op_len, "__driver_error") || op_is(OP, op_len, "__child_trap") || op_is(OP, op_len, "__forged_handle"))) {
        /* Adversarial probe: intentionally ignore the callback error. */
        discriminant = 0u;
    }
    u32 result_ptr = le32(RET_AREA + 4);
    u32 result_len = le32(RET_AREA + 8);
    if (discriminant > 1u || result_len > COMPONENT_LIMIT) {
        return error_result("child_result_invalid");
    }
    RESULT[0] = discriminant;
    RESULT[1] = result_ptr;
    RESULT[2] = result_len;
    return (u32)(unsigned long)RESULT;
}
