/* V29 G7-4 qualification guest: a real read-only query caller.
 *
 * This is a test fixture, not a production guest. It is compiled into a
 * private scratch directory by `test_g7_query.py` and is never part of the
 * shipped guest tree.
 *
 * It consumes the same closed wrapper as the production host guest:
 *   16-byte domain tag, u32be input length, raw child input,
 *   then entries {u64be handle, u8 kind, u16be op length, op bytes}.
 *
 * It walks every entry and separates kind 1 (invoke) from kind 2 (query),
 * which is what makes a real query handle reachable. The raw child input
 * selects the mode:
 *
 *   "q<owner>:<low>"      one query on the first kind-2 handle
 *   "c<owner>:<low>"      repeat the query on one handle until it is refused,
 *                         then return the number of successes as "c=<n>"
 *   "k<owner>:<low>"      parent query, then invoke a child that queries and
 *                         then fails, so the child's subtree is rolled back
 *   "f<owner>:<low>"      one query, then a deliberate guest error
 *   "n<owner>:<low>"      one query on the first kind-2 handle, then invoke a
 *                         host child that queries the same snapshot; the reply
 *                         is u32be parent length, parent bytes, child bytes
 *   "e<owner>:<low>"      one query that is expected to return a typed SQL
 *                         error; the guest handles it and still succeeds
 *   "x"                   no query: report the kind byte of every entry
 *   "o"                   report each kind digit, u8 op length and op bytes
 *
 * The parameter payload is the canonical int4 codec: u8 version, u8 count,
 * then big-endian int4 values in schema order.
 */

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;

#define COMPONENT_LIMIT 65536u
#define MESSAGE_MAX 64u
#define RESULT_CAP 65536u
#define ARENA_BYTES 1048576u
#define MAX_ENTRIES 40u

__attribute__((import_module("$root"), import_name("invoke")))
extern void host_invoke(u64 handle, u32 op_ptr, u32 op_len, u32 payload_ptr,
                        u32 payload_len, u32 retptr);

__attribute__((import_module("$root"), import_name("query")))
extern void host_query(u64 handle, u32 params_ptr, u32 params_len, u32 retptr);

static u32 RESULT[3];
static u8 MESSAGE[MESSAGE_MAX];
static u8 RET_AREA[64];
static u8 CHILD_RET[64];
static u8 PAYLOAD[RESULT_CAP];
static u8 OP[32];
static u8 PARAMS[64];
static u8 REPORT[512];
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

static void put_be32(u8 *p, u32 value) {
    p[0] = (u8)((value >> 24) & 0xffu);
    p[1] = (u8)((value >> 16) & 0xffu);
    p[2] = (u8)((value >> 8) & 0xffu);
    p[3] = (u8)(value & 0xffu);
}

static u32 message_len(const char *text) {
    u32 n = 0;
    while (n < MESSAGE_MAX && text[n] != '\0') {
        MESSAGE[n] = (u8)text[n];
        n += 1;
    }
    return n;
}

static u32 error_result(const char *text) {
    RESULT[0] = 1u;
    RESULT[1] = (u32)(unsigned long)MESSAGE;
    RESULT[2] = message_len(text);
    return (u32)(unsigned long)RESULT;
}

static u32 ok_result(const u8 *bytes, u32 len) {
    RESULT[0] = 0u;
    RESULT[1] = (u32)(unsigned long)bytes;
    RESULT[2] = len;
    return (u32)(unsigned long)RESULT;
}

/* Parse a small unsigned decimal prefix. Returns 0 when no digit is present. */
static u32 parse_decimal(const u8 *text, u32 len, u32 *offset, u32 *out) {
    u32 value = 0u;
    u32 seen = 0u;
    while (*offset < len) {
        u8 c = text[*offset];
        if (c < '0' || c > '9') {
            break;
        }
        value = value * 10u + (u32)(c - '0');
        *offset += 1u;
        seen = 1u;
    }
    *out = value;
    return seen;
}

/* Build the canonical two-parameter int4 payload. */
static u32 build_params(u32 owner, u32 low) {
    PARAMS[0] = 1u;      /* codec version */
    PARAMS[1] = 2u;      /* field count */
    put_be32(PARAMS + 2, owner);
    put_be32(PARAMS + 6, low);
    return 10u;
}

/* Run one query on `handle` and copy the guarded outcome into `dest`.
 * Returns the discriminant, or 2 when the callback shape is unusable.
 */
static u32 run_query(u64 handle, u32 params_len, u8 *ret_area, u32 *out_len) {
    host_query(handle, (u32)(unsigned long)PARAMS, params_len,
               (u32)(unsigned long)ret_area);
    u32 discriminant = le32(ret_area);
    u32 ptr = le32(ret_area + 4);
    u32 len = le32(ret_area + 8);
    if (discriminant > 1u || len > COMPONENT_LIMIT || ptr == 0u) {
        *out_len = 0u;
        return 2u;
    }
    *out_len = len;
    return discriminant;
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
    if (input_len < 20u) {
        return error_result("host_input_truncated");
    }
    u32 payload_len = be32(input + 16);
    if (payload_len > RESULT_CAP || input_len < 20u + payload_len) {
        return error_result("host_input_invalid");
    }
    const u8 *request = input + 20u;
    const u8 *cap = input + 20u + payload_len;
    u32 remaining = input_len - (20u + payload_len);

    /* Walk every entry. A wrapper is only well formed when it accounts for
     * exactly the remaining bytes and never exceeds the entry ceiling.
     */
    u64 query_handle = 0ull;
    u64 invoke_handle = 0ull;
    u32 entries = 0u;
    u32 report_len = 0u;
    const int report_ops = payload_len == 1u && request[0] == (u8)'o';
    while (remaining >= 11u) {
        if (entries >= MAX_ENTRIES) {
            return error_result("host_entries_overflow");
        }
        u64 handle = be64(cap);
        u32 kind = (u32)cap[8];
        u32 op_len = ((u32)cap[9] << 8) | (u32)cap[10];
        if (op_len == 0u || op_len > 32u || remaining < 11u + op_len) {
            return error_result("host_capability_invalid");
        }
        if (kind == 2u && query_handle == 0ull) {
            query_handle = handle;
        } else if (kind == 1u && invoke_handle == 0ull) {
            invoke_handle = handle;
        }
        if (report_len + 1u + (report_ops ? 1u + op_len : 0u) > sizeof(REPORT)) {
            return error_result("host_report_overflow");
        }
        REPORT[report_len++] = (u8)('0' + kind);
        if (report_ops) {
            REPORT[report_len++] = (u8)op_len;
            for (u32 i = 0u; i < op_len; ++i) {
                REPORT[report_len++] = cap[11u + i];
            }
        }
        cap += 11u + op_len;
        remaining -= 11u + op_len;
        entries += 1u;
    }
    if (remaining != 0u) {
        return error_result("host_capability_trailing");
    }

    if (report_ops || (payload_len == 1u && request[0] == (u8)'x')) {
        return ok_result(REPORT, report_len);
    }
    if (payload_len < 3u || query_handle == 0ull) {
        return error_result("host_query_handle_absent");
    }

    u32 offset = 1u;
    u32 owner = 0u;
    u32 low = 0u;
    if (!parse_decimal(request, payload_len, &offset, &owner)) {
        return error_result("host_request_invalid");
    }
    if (offset >= payload_len || request[offset] != (u8)':') {
        return error_result("host_request_invalid");
    }
    offset += 1u;
    if (!parse_decimal(request, payload_len, &offset, &low)) {
        return error_result("host_request_invalid");
    }

    u32 params_len = build_params(owner, low);
    u32 result_len = 0u;
    u32 discriminant = run_query(query_handle, params_len, RET_AREA, &result_len);

    if (request[0] == (u8)'e') {
        /* A typed SQL error is data. The guest handles it and still succeeds,
         * which is what proves a recoverable error is not terminal.
         */
        if (discriminant != 0u) {
            return error_result("host_query_error_unexpected");
        }
        u8 *bytes = (u8 *)(unsigned long)le32(RET_AREA + 4);
        return ok_result(bytes, result_len);
    }
    if (discriminant != 0u) {
        /* A cap refusal or a capability refusal is terminal: the guest cannot
         * turn it into a success by ignoring it.
         */
        return error_result("host_query_refused");
    }

    if (request[0] == (u8)'q') {
        u8 *bytes = (u8 *)(unsigned long)le32(RET_AREA + 4);
        return ok_result(bytes, result_len);
    }

    if (request[0] == (u8)'f') {
        /* The query already ran and was logged inside this frame. Returning a
         * guest error here makes the frame's own subtree roll back, so its
         * query log must disappear with it.
         */
        return error_result("host_query_then_fail");
    }

    if (request[0] == (u8)'c') {
        /* Repeat the query on the same handle inside one root. The tree's
         * cumulative allowance is charged per call, so this must eventually be
         * refused rather than allowed to continue.
         */
        u32 successes = 1u;
        /* Optional c<first>:<last>:<calls>, including the initial read. */
        u32 calls = 32u;
        if (offset < payload_len) {
            if (request[offset++] != (u8)':' ||
                !parse_decimal(request, payload_len, &offset, &calls) ||
                offset != payload_len || calls == 0u || calls > 32u) {
                return error_result("host_request_invalid");
            }
        }
        for (u32 attempt = 1u; attempt < calls; attempt++) {
            u32 loop_len = 0u;
            u32 loop_discriminant = run_query(query_handle, params_len, RET_AREA, &loop_len);
            if (loop_discriminant != 0u) {
                break;
            }
            successes += 1u;
        }
        u8 digits[12];
        u32 digits_len = 0u;
        u32 value = successes;
        if (value == 0u) {
            digits[digits_len++] = (u8)'0';
        }
        while (value > 0u) {
            digits[digits_len++] = (u8)('0' + (value % 10u));
            value /= 10u;
        }
        REPORT[0] = (u8)'c';
        REPORT[1] = (u8)'=';
        u32 report_len = 2u;
        while (digits_len > 0u) {
            REPORT[report_len++] = digits[--digits_len];
        }
        return ok_result(REPORT, report_len);
    }

    if (invoke_handle == 0ull) {
        return error_result("host_invoke_handle_absent");
    }
    u32 op_index;
    /* The invoke handle's own op bytes live in its entry; walk again to the
     * first kind-1 entry and copy them.
     */
    const u8 *walk = input + 20u + payload_len;
    u32 walk_remaining = input_len - (20u + payload_len);
    u32 walk_op_len = 0u;
    while (walk_remaining >= 11u) {
        u32 kind = (u32)walk[8];
        u32 op_len = ((u32)walk[9] << 8) | (u32)walk[10];
        if (kind == 1u) {
            walk_op_len = op_len;
            for (op_index = 0u; op_index < op_len && op_index < 32u; op_index++) {
                OP[op_index] = walk[11u + op_index];
            }
            break;
        }
        walk += 11u + op_len;
        walk_remaining -= 11u + op_len;
    }
    if (walk_op_len == 0u) {
        return error_result("host_invoke_op_absent");
    }

    /* "n": the child receives a "q" request, so it performs exactly one query
     * on its own handle and returns its bytes. The child never recurses.
     */
    u32 child_payload_len = 0u;
    PAYLOAD[child_payload_len++] = (request[0] == (u8)'k') ? (u8)'f' : (u8)'q';
    {
        u8 digits[12];
        u32 digits_len = 0u;
        u32 value = owner;
        if (value == 0u) {
            digits[digits_len++] = (u8)'0';
        }
        while (value > 0u) {
            digits[digits_len++] = (u8)('0' + (value % 10u));
            value /= 10u;
        }
        while (digits_len > 0u) {
            PAYLOAD[child_payload_len++] = digits[--digits_len];
        }
    }
    PAYLOAD[child_payload_len++] = (u8)':';
    {
        u8 digits[12];
        u32 digits_len = 0u;
        u32 value = low;
        if (value == 0u) {
            digits[digits_len++] = (u8)'0';
        }
        while (value > 0u) {
            digits[digits_len++] = (u8)('0' + (value % 10u));
            value /= 10u;
        }
        while (digits_len > 0u) {
            PAYLOAD[child_payload_len++] = digits[--digits_len];
        }
    }

    host_invoke(invoke_handle, (u32)(unsigned long)OP, walk_op_len,
                (u32)(unsigned long)PAYLOAD, child_payload_len,
                (u32)(unsigned long)CHILD_RET);
    u32 child_discriminant = le32(CHILD_RET);
    if (child_discriminant != 0u) {
        return error_result("host_child_refused");
    }
    u32 child_ptr = le32(CHILD_RET + 4);
    u32 child_len = le32(CHILD_RET + 8);
    if (child_ptr == 0u || child_len > COMPONENT_LIMIT) {
        return error_result("host_child_invalid");
    }
    u8 *parent_bytes = (u8 *)(unsigned long)le32(RET_AREA + 4);
    u8 *child_bytes = (u8 *)(unsigned long)child_ptr;
    u8 *joined = (u8 *)cabi_realloc((void *)0, 0u, 1u, result_len + child_len + 4u);
    if (joined == (void *)0) {
        return error_result("host_join_alloc_failed");
    }
    /* Length-prefixed, so a result byte that happens to equal a separator can
     * never be mistaken for a field boundary.
     */
    put_be32(joined, result_len);
    for (op_index = 0u; op_index < result_len; op_index++) {
        joined[4u + op_index] = parent_bytes[op_index];
    }
    for (op_index = 0u; op_index < child_len; op_index++) {
        joined[4u + result_len + op_index] = child_bytes[op_index];
    }
    return ok_result(joined, result_len + child_len + 4u);
}
