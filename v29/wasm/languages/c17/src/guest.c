/* V29 G6-2 formal C17 guest for `pgagent:fiber-core@1.0.0#fiber`.
 *
 * Freestanding wasm32 core module: no libc, no WASI, zero imports, no host
 * features, no dynamic allocation beyond the fixed static heap below.
 *
 * Entry point (canonical ABI, world `fiber`):
 *
 *   step(input: list<u8>) -> result<list<u8>, string>
 *
 * `input` is the COMPLETE canonical `v29-harness-envelope-v1` request CBOR
 * (docs/designs/v29-g6-guest-contract-2026-12-28.md section 4.1/4.2) and the
 * returned list is the COMPLETE canonical `v29-harness-envelope-v1` response
 * CBOR (section 4.3).  It is NOT a bare step payload.
 *
 * Frozen test semantics (contract section 4.6, semantics id g6-dispatch-u53-v1):
 *
 *   - accept only `kind="dispatch"` with `call.op="invoke"`;
 *   - `call.input` must be exactly 8 bytes, big-endian unsigned N,
 *     0 <= N <= 9,007,199,254,740,991 (Uint53);
 *   - success business output is the compact canonical S1 JSON
 *     `{"output":{"value":N},"status":"ok","usage":null}` (UTF-8, no LF,
 *     decimal without leading zeros);
 *   - success response is canonical CBOR `{v:1, output:<bstr>, disposition:"ok"}`
 *     with `usage` omitted;
 *   - guest-level failures are still returned as a *successful* canonical ABI
 *     `result` whose payload is the canonical CBOR error response.  The ABI
 *     `err` variant is reserved for the (unreachable) case where no response
 *     document can be produced at all.
 *
 * Canonical CBOR is enforced and never "best effort": definite lengths only,
 * shortest-form arguments, strict UTF-8 text, text map keys in encoded-key
 * order, no duplicate keys, no unknown keys, no negative integers, no floats,
 * no tags, no null, no trailing bytes, closed request fields, and G5 budget
 * ceilings.  Any violation yields disposition `error` / code `invalid_input`.
 *
 * Canonical ABI result tuple for `result<list<u8>, string>` (see the proven
 * fixture recipe in v29/tests/fixtures/harness_dispatch/c17/src/normal.c):
 *
 *   +0 i32 discriminant (0 = ok, 1 = err)
 *   +4 i32 payload pointer
 *   +8 i32 payload length
 *
 * The static result area below is returned as a single i32 pointer, which is
 * the core signature produced by `wasm-tools component new` for this WIT.
 */

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;

/* ------------------------------------------------------------------------- */
/* Frozen limits (docs/designs/v29-g6-guest-contract-2026-12-28.md 4.4)      */
/* ------------------------------------------------------------------------- */

#define DOC_LIMIT 1048576u        /* L2 document ceiling: 1 MiB               */
#define HEAP_CAP (1088u * 1024u)  /* static heap: 1 MiB input + response slack */
#define UINT53_MAX 9007199254740991ull
#define FUEL_MAX 1000000000ull
#define INPUT_BYTES_MAX 1048576ull
#define MEMORY_BYTES_MAX 16777216ull
#define OUTPUT_BYTES_MAX 1048576ull
#define TABLE_MAX 1024ull
#define STATE_BYTES_MAX 65536ull

#define S1_ABI_LEN 30u
#define BIZ_MAX 96u   /* longest business JSON: 64 bytes for a 16-digit N  */
#define RESP_MAX 512u /* longest response document is well under 200 bytes */

/* ------------------------------------------------------------------------- */
/* Static storage                                                            */
/* ------------------------------------------------------------------------- */

static u8 heap[HEAP_CAP] __attribute__((aligned(8)));
static u32 heap_used;
static u32 result_area[3];
static u8 biz[BIZ_MAX];
static u8 resp[RESP_MAX];
static u32 resp_len;
static u32 g_detail;

static const char S1_ABI[] = "pgagent:fiber-core@1.0.0#fiber";
static const char CODE_INVALID_INPUT[] = "invalid_input";
static const char CODE_UNSUPPORTED_OP[] = "unsupported_operation";
static const char CODE_OUTCOME_UNKNOWN[] = "outcome_unknown";

/* ------------------------------------------------------------------------- */
/* Guest error detail strings (public-safe, stable, no host/authority codes) */
/* ------------------------------------------------------------------------- */

enum {
    D_EMPTY = 1,
    D_DOC_TOO_LARGE,
    D_MALFORMED,
    D_NONCANONICAL,
    D_TRAILING,
    D_NOT_MAP,
    D_BAD_MAP_SIZE,
    D_NOT_TEXT,
    D_NOT_BYTES,
    D_BAD_UTF8,
    D_UNKNOWN_KEY,
    D_MISSING_FIELD,
    D_BAD_TYPE,
    D_BAD_V,
    D_BAD_KIND,
    D_BAD_ABI,
    D_BAD_UUID,
    D_BAD_ATTEMPT,
    D_BAD_FENCE,
    D_BAD_GENERATION,
    D_BAD_PAIR,
    D_BAD_KEY,
    D_BAD_OP,
    D_BAD_DEPTH,
    D_BAD_FUEL,
    D_BAD_INPUT_BYTES,
    D_BAD_MEMORY_BYTES,
    D_BAD_OUTPUT_BYTES,
    D_BAD_TABLE,
    D_BAD_STATE_BYTES,
    D_BAD_STATE_REVISION,
    D_BAD_EXPECT,
    D_DOC_OVER_BUDGET,
    D_BAD_INPUT_LEN,
    D_INPUT_OVER_UINT53,
    D_UNSUPPORTED_OP,
    D_OUTCOME_UNKNOWN,
    D_INTERNAL
};

static const char *detail_text(u32 code) {
    switch (code) {
        case D_EMPTY:
            return "request document must not be empty";
        case D_DOC_TOO_LARGE:
            return "request document exceeds the 1 MiB document limit";
        case D_MALFORMED:
            return "malformed CBOR item";
        case D_NONCANONICAL:
            return "non-canonical CBOR encoding";
        case D_TRAILING:
            return "trailing bytes after request document";
        case D_NOT_MAP:
            return "request must be a definite-length CBOR map";
        case D_BAD_MAP_SIZE:
            return "CBOR map has too many entries";
        case D_NOT_TEXT:
            return "field must be a CBOR text value";
        case D_NOT_BYTES:
            return "field must be a CBOR byte string value";
        case D_BAD_UTF8:
            return "text value is not valid UTF-8";
        case D_UNKNOWN_KEY:
            return "unexpected, duplicate, or out-of-order map key";
        case D_MISSING_FIELD:
            return "request is missing a required field";
        case D_BAD_TYPE:
            return "field has the wrong CBOR type";
        case D_BAD_V:
            return "v must be exactly 1";
        case D_BAD_KIND:
            return "kind must be dispatch";
        case D_BAD_ABI:
            return "harness.abi_version is not pgagent:fiber-core@1.0.0#fiber";
        case D_BAD_UUID:
            return "identifier is not a lowercase canonical UUID";
        case D_BAD_ATTEMPT:
            return "assoc.attempt is not a positive Uint53";
        case D_BAD_FENCE:
            return "assoc.fence must not exceed assoc.attempt";
        case D_BAD_GENERATION:
            return "assoc.generation is not a Uint53";
        case D_BAD_PAIR:
            return "assoc.run_id and assoc.generation must appear together";
        case D_BAD_KEY:
            return "call.key must be 1..256 UTF-8 bytes without control characters or surrounding whitespace";
        case D_BAD_OP:
            return "call.op must be 1..128 UTF-8 bytes";
        case D_BAD_DEPTH:
            return "budget.depth must be exactly 1";
        case D_BAD_FUEL:
            return "budget.fuel is outside the frozen ceiling";
        case D_BAD_INPUT_BYTES:
            return "budget.input_bytes is outside the frozen ceiling";
        case D_BAD_MEMORY_BYTES:
            return "budget.memory_bytes is outside the frozen ceiling";
        case D_BAD_OUTPUT_BYTES:
            return "budget.output_bytes is outside the frozen ceiling";
        case D_BAD_TABLE:
            return "budget.table_elements is outside the frozen ceiling";
        case D_BAD_STATE_BYTES:
            return "state.bytes is outside the frozen state limit";
        case D_BAD_STATE_REVISION:
            return "state.revision is not a Uint53";
        case D_BAD_EXPECT:
            return "expect.output_schema_version must be exactly 1";
        case D_DOC_OVER_BUDGET:
            return "request document exceeds budget.input_bytes";
        case D_BAD_INPUT_LEN:
            return "call.input must be exactly 8 bytes";
        case D_INPUT_OVER_UINT53:
            return "call.input exceeds Uint53";
        case D_UNSUPPORTED_OP:
            return "operation is not supported by the G6 baseline guest";
        case D_OUTCOME_UNKNOWN:
            return "guest step outcome could not be determined";
        default:
            return "guest could not process the request";
    }
}

/* ------------------------------------------------------------------------- */
/* Heap and canonical ABI plumbing                                           */
/* ------------------------------------------------------------------------- */

static void trap(void) { __builtin_trap(); }

static u32 slen(const char *s) {
    u32 n = 0u;
    while (s[n] != '\0') n++;
    return n;
}

__attribute__((export_name("cabi_realloc")))
u32 cabi_realloc(u32 old_ptr, u32 old_size, u32 align, u32 new_size) {
    (void)old_ptr;
    (void)old_size;
    if (new_size == 0u) return (u32)(unsigned long)heap;
    if ((align & (align - 1u)) != 0u) trap(); /* alignment must be a power of two */
    if (align == 0u) align = 1u;
    u32 p = (heap_used + align - 1u) & ~(align - 1u);
    if (new_size > HEAP_CAP || p > HEAP_CAP - new_size) trap();
    heap_used = p + new_size;
    return (u32)(unsigned long)heap + p;
}

static u32 copy_out(const u8 *bytes, u32 len) {
    u32 out_ptr = cabi_realloc(0u, 0u, 1u, len);
    volatile u8 *dst = (volatile u8 *)(unsigned long)out_ptr;
    for (u32 i = 0u; i < len; i++) dst[i] = bytes[i];
    return out_ptr;
}

static u32 reply(const u8 *doc, u32 len) {
    result_area[0] = 0u;
    result_area[1] = copy_out(doc, len);
    result_area[2] = len;
    return (u32)(unsigned long)result_area;
}

/* Unreachable in practice: the guest can always encode an error document. Kept
 * so that an internal encoder failure still fails closed as ABI `err`. */
static u32 reply_internal(void) {
    static const u8 msg[] = "guest could not encode a response";
    u32 len = (u32)(sizeof(msg) - 1u);
    result_area[0] = 1u;
    result_area[1] = copy_out(msg, len);
    result_area[2] = len;
    return (u32)(unsigned long)result_area;
}

static u32 reply_denied(void) {
    static const u8 msg[] = "guest step denied";
    u32 len = (u32)(sizeof(msg) - 1u);
    result_area[0] = 1u;
    result_area[1] = copy_out(msg, len);
    result_area[2] = len;
    return (u32)(unsigned long)result_area;
}

/* ------------------------------------------------------------------------- */
/* Response writers (canonical CBOR, encoded-key order v < output < disposition) */
/* ------------------------------------------------------------------------- */

static void w8(u32 v) {
    if (resp_len >= RESP_MAX) trap();
    resp[resp_len++] = (u8)v;
}

static void w_lit(const char *s, u32 n) {
    for (u32 i = 0u; i < n; i++) w8((u32)(u8)s[i]);
}

static void w_text_head(u32 n) {
    if (n < 24u) {
        w8(0x60u + n);
    } else if (n < 256u) {
        w8(0x78u);
        w8(n);
    } else {
        w8(0x79u);
        w8((n >> 8) & 0xffu);
        w8(n & 0xffu);
    }
}

static void w_bytes_head(u32 n) {
    if (n < 24u) {
        w8(0x40u + n);
    } else if (n < 256u) {
        w8(0x58u);
        w8(n);
    } else {
        w8(0x59u);
        w8((n >> 8) & 0xffu);
        w8(n & 0xffu);
    }
}

/* Divide a u64 by 10 without a 64-bit division libcall. */
static u64 div10(u64 v, u32 *rem) {
    u64 q = 0ull;
    u32 r = 0u;
    for (int i = 63; i >= 0; i--) {
        r = (r << 1) | (u32)((v >> (u32)i) & 1ull);
        q <<= 1;
        if (r >= 10u) {
            r -= 10u;
            q |= 1ull;
        }
    }
    *rem = r;
    return q;
}

/* Business output: {"output":{"value":N},"status":"ok","usage":null} */
static u32 build_business(u64 n) {
    static const char PREFIX[] = "{\"output\":{\"value\":";
    static const char SUFFIX[] = "},\"status\":\"ok\",\"usage\":null}";
    u32 len = 0u;
    for (u32 i = 0u; i < (u32)(sizeof(PREFIX) - 1u); i++) biz[len++] = (u8)PREFIX[i];
    u8 digits[20];
    u32 nd = 0u;
    if (n == 0ull) {
        digits[nd++] = '0';
    } else {
        u64 rest = n;
        while (rest != 0ull) {
            u32 rem = 0u;
            rest = div10(rest, &rem);
            digits[nd++] = (u8)('0' + rem);
        }
    }
    for (u32 i = 0u; i < nd; i++) biz[len++] = digits[nd - 1u - i];
    for (u32 i = 0u; i < (u32)(sizeof(SUFFIX) - 1u); i++) biz[len++] = (u8)SUFFIX[i];
    return len;
}

static u32 ok_response(u64 n) {
    u32 bl = build_business(n);
    resp_len = 0u;
    w8(0xa3u);            /* map(3)                                       */
    w8(0x61u); w8('v');   /* "v"                                          */
    w8(0x01u);            /* 1                                            */
    w8(0x66u); w_lit("output", 6u);
    w_bytes_head(bl);
    for (u32 i = 0u; i < bl; i++) w8(biz[i]);
    w8(0x6bu); w_lit("disposition", 11u);
    w8(0x62u); w_lit("ok", 2u);
    return reply(resp, resp_len);
}

/* Error response: {v:1, error:{code,detail}, disposition:error|refused} */
static u32 err_response(const char *code, u32 code_len, u32 detail, u32 refused) {
    const char *dt = detail_text(detail);
    u32 dl = slen(dt);
    resp_len = 0u;
    w8(0xa3u);
    w8(0x61u); w8('v');
    w8(0x01u);
    w8(0x65u); w_lit("error", 5u);
    w8(0xa2u);
    w8(0x64u); w_lit("code", 4u);
    w_text_head(code_len);
    w_lit(code, code_len);
    w8(0x66u); w_lit("detail", 6u);
    w_text_head(dl);
    w_lit(dt, dl);
    w8(0x6bu); w_lit("disposition", 11u);
    if (refused != 0u) {
        w8(0x67u); w_lit("refused", 7u);
    } else {
        w8(0x65u); w_lit("error", 5u);
    }
    return reply(resp, resp_len);
}

static u32 fail_response(u32 detail) {
    return err_response(CODE_INVALID_INPUT, (u32)(sizeof("invalid_input") - 1u), detail, 0u);
}

static u32 refused_response(u32 detail) {
    return err_response(CODE_UNSUPPORTED_OP, (u32)(sizeof("unsupported_operation") - 1u), detail, 1u);
}

static u32 unknown_response(void) {
    const char *dt = detail_text(D_OUTCOME_UNKNOWN);
    u32 dl = slen(dt);
    resp_len = 0u;
    w8(0xa3u);
    w8(0x61u); w8('v');
    w8(0x01u);
    w8(0x65u); w_lit("error", 5u);
    w8(0xa2u);
    w8(0x64u); w_lit("code", 4u);
    w_text_head((u32)(sizeof(CODE_OUTCOME_UNKNOWN) - 1u));
    w_lit(CODE_OUTCOME_UNKNOWN, (u32)(sizeof(CODE_OUTCOME_UNKNOWN) - 1u));
    w8(0x66u); w_lit("detail", 6u);
    w_text_head(dl);
    w_lit(dt, dl);
    w8(0x6bu); w_lit("disposition", 11u);
    w8(0x67u); w_lit("unknown", 7u);
    return reply(resp, resp_len);
}

/* ------------------------------------------------------------------------- */
/* Strict canonical CBOR reader                                              */
/* ------------------------------------------------------------------------- */

typedef struct {
    const u8 *b;
    u32 n;
    u32 pos;
} Reader;

typedef struct {
    u32 op_off;
    u32 op_len;
    u32 in_off;
    u32 in_len;
    u64 input_bytes; /* budget.input_bytes */
    u64 attempt;
    u64 fence;
    u32 has_run;
    u32 has_generation;
} Ctx;

static int fail(u32 detail) {
    g_detail = detail;
    return 0;
}

static int eq_bytes(const u8 *p, const char *lit, u32 n) {
    for (u32 i = 0u; i < n; i++) {
        if (p[i] != (u8)lit[i]) return 0;
    }
    return 1;
}

/* Read one item head.  Rejects indefinite lengths, reserved additional
 * information, and non-shortest arguments. */
static int head(Reader *r, u32 *major, u64 *arg) {
    if (r->pos >= r->n) return fail(D_MALFORMED);
    u32 ib = r->b[r->pos++];
    u32 ai = ib & 31u;
    *major = ib >> 5;
    if (ai < 24u) {
        *arg = (u64)ai;
        return 1;
    }
    if (ai == 24u) {
        if (r->n - r->pos < 1u) return fail(D_MALFORMED);
        u32 v = r->b[r->pos];
        r->pos += 1u;
        if (v < 24u) return fail(D_NONCANONICAL);
        *arg = (u64)v;
        return 1;
    }
    if (ai == 25u) {
        if (r->n - r->pos < 2u) return fail(D_MALFORMED);
        u32 v = ((u32)r->b[r->pos] << 8) | (u32)r->b[r->pos + 1u];
        r->pos += 2u;
        if (v < 256u) return fail(D_NONCANONICAL);
        *arg = (u64)v;
        return 1;
    }
    if (ai == 26u) {
        if (r->n - r->pos < 4u) return fail(D_MALFORMED);
        u32 v = ((u32)r->b[r->pos] << 24) | ((u32)r->b[r->pos + 1u] << 16) |
                ((u32)r->b[r->pos + 2u] << 8) | (u32)r->b[r->pos + 3u];
        r->pos += 4u;
        if (v < 65536u) return fail(D_NONCANONICAL);
        *arg = (u64)v;
        return 1;
    }
    if (ai == 27u) {
        if (r->n - r->pos < 8u) return fail(D_MALFORMED);
        u64 v = 0ull;
        for (u32 i = 0u; i < 8u; i++) v = (v << 8) | (u64)r->b[r->pos + i];
        r->pos += 8u;
        if (v < 4294967296ull) return fail(D_NONCANONICAL);
        *arg = v;
        return 1;
    }
    return fail(D_MALFORMED); /* indefinite (31) and reserved (28..30) */
}

static int text_span(Reader *r, u32 *off, u32 *len) {
    u32 major;
    u64 arg;
    if (!head(r, &major, &arg)) return 0;
    if (major != 3u) return fail(D_NOT_TEXT);
    if (arg > (u64)(r->n - r->pos)) return fail(D_MALFORMED);
    *off = r->pos;
    *len = (u32)arg;
    r->pos += (u32)arg;
    return 1;
}

static int bytes_span(Reader *r, u32 *off, u32 *len) {
    u32 major;
    u64 arg;
    if (!head(r, &major, &arg)) return 0;
    if (major != 2u) return fail(D_NOT_BYTES);
    if (arg > (u64)(r->n - r->pos)) return fail(D_MALFORMED);
    *off = r->pos;
    *len = (u32)arg;
    r->pos += (u32)arg;
    return 1;
}

static int uint_field(Reader *r, u64 min, u64 max, u32 detail, u64 *out) {
    u32 major;
    u64 arg;
    if (!head(r, &major, &arg)) return 0;
    if (major != 0u) return fail(D_BAD_TYPE); /* negative ints are major 1 */
    if (arg < min || arg > max) return fail(detail);
    *out = arg;
    return 1;
}

/* Strict UTF-8 (RFC 3629): no overlongs, no surrogates, max U+10FFFF. */
static int utf8_ok(const u8 *p, u32 n) {
    u32 i = 0u;
    while (i < n) {
        u32 c = p[i];
        if (c < 0x80u) {
            i++;
            continue;
        }
        u32 need;
        u32 lo = 0x80u;
        u32 hi = 0xbfu;
        if (c >= 0xc2u && c <= 0xdfu) {
            need = 1u;
        } else if (c == 0xe0u) {
            need = 2u;
            lo = 0xa0u;
        } else if (c >= 0xe1u && c <= 0xecu) {
            need = 2u;
        } else if (c == 0xedu) {
            need = 2u;
            hi = 0x9fu;
        } else if (c >= 0xeeu && c <= 0xefu) {
            need = 2u;
        } else if (c == 0xf0u) {
            need = 3u;
            lo = 0x90u;
        } else if (c >= 0xf1u && c <= 0xf3u) {
            need = 3u;
        } else if (c == 0xf4u) {
            need = 3u;
            hi = 0x8fu;
        } else {
            return 0;
        }
        if (i + need >= n) return 0;
        u32 c1 = p[i + 1u];
        if (c1 < lo || c1 > hi) return 0;
        for (u32 k = 2u; k <= need; k++) {
            u32 ck = p[i + k];
            if (ck < 0x80u || ck > 0xbfu) return 0;
        }
        i += need + 1u;
    }
    return 1;
}

static int hex_lower(u32 c) {
    return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f');
}

/* Lowercase canonical UUID: 8-4-4-4-12. */
static int uuid_ok(const u8 *p, u32 n, u32 nonzero) {
    static const u32 DASH[4] = {8u, 13u, 18u, 23u};
    if (n != 36u) return 0;
    u32 dashes = 0u;
    for (u32 i = 0u; i < n; i++) {
        if (dashes < 4u && i == DASH[dashes]) {
            if (p[i] != '-') return 0;
            dashes++;
        } else if (!hex_lower((u32)p[i])) {
            return 0;
        }
    }
    if (dashes != 4u) return 0;
    if (nonzero != 0u) {
        u32 all_zero = 1u;
        for (u32 i = 0u; i < n; i++) {
            if (p[i] != '-' && p[i] != '0') {
                all_zero = 0u;
                break;
            }
        }
        if (all_zero != 0u) return 0;
    }
    return 1;
}

static int ascii_space(u32 c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r';
}

/* call.key: 1..256 UTF-8 bytes, no control characters (Cc incl. C1), and
 * non-whitespace without leading/trailing ASCII whitespace. */
static int key_ok(const u8 *p, u32 n) {
    if (n < 1u || n > 256u) return 0;
    for (u32 i = 0u; i < n; i++) {
        u32 c = p[i];
        if (c < 0x20u || c == 0x7fu) return 0;
        if (c == 0xc2u && i + 1u < n && p[i + 1u] >= 0x80u && p[i + 1u] <= 0x9fu) return 0;
    }
    if (ascii_space((u32)p[0]) || ascii_space((u32)p[n - 1u])) return 0;
    return 1;
}

/* ------------------------------------------------------------------------- */
/* Closed request schema                                                     */
/* ------------------------------------------------------------------------- */

enum {
    F_V = 1,
    F_KIND,
    F_HARNESS,
    F_ASSOC,
    F_CALL,
    F_STATE,
    F_EXPECT,
    F_BUILD_ID,
    F_ABI,
    F_ARTIFACT_ID,
    F_FENCE,
    F_RUN_ID,
    F_ATTEMPT,
    F_FIBER_ID,
    F_EFFECT_ID,
    F_EPISODE_ID,
    F_GENERATION,
    F_HARNESS_ATTEMPT_ID,
    F_OP,
    F_KEY,
    F_INPUT,
    F_BUDGET,
    F_FUEL,
    F_DEPTH,
    F_INPUT_BYTES,
    F_MEMORY_BYTES,
    F_OUTPUT_BYTES,
    F_TABLE_ELEMENTS,
    F_STATE_BYTES,
    F_STATE_REVISION,
    F_OUTPUT_SCHEMA_VERSION
};

typedef struct {
    const char *name;
    u8 name_len;
    u8 required;
    u8 tag;
} Field;

/* Field tables are listed in canonical encoded-key order: text-key length
 * first, then lexicographic.  Parsing walks them strictly in order, so
 * out-of-order keys, duplicates, and unknown keys all fail closed. */
static const Field TOP_FIELDS[] = {
    {"v", 1u, 1u, F_V},          {"call", 4u, 1u, F_CALL},
    {"kind", 4u, 1u, F_KIND},    {"assoc", 5u, 1u, F_ASSOC},
    {"state", 5u, 0u, F_STATE},  {"expect", 6u, 1u, F_EXPECT},
    {"harness", 7u, 1u, F_HARNESS},
};
static const Field HARNESS_FIELDS[] = {
    {"build_id", 8u, 1u, F_BUILD_ID},
    {"abi_version", 11u, 1u, F_ABI},
    {"logical_artifact_id", 19u, 1u, F_ARTIFACT_ID},
};
static const Field ASSOC_FIELDS[] = {
    {"fence", 5u, 1u, F_FENCE},
    {"run_id", 6u, 0u, F_RUN_ID},
    {"attempt", 7u, 1u, F_ATTEMPT},
    {"fiber_id", 8u, 1u, F_FIBER_ID},
    {"effect_id", 9u, 1u, F_EFFECT_ID},
    {"episode_id", 10u, 1u, F_EPISODE_ID},
    {"generation", 10u, 0u, F_GENERATION},
    {"harness_attempt_id", 18u, 1u, F_HARNESS_ATTEMPT_ID},
};
static const Field CALL_FIELDS[] = {
    {"op", 2u, 1u, F_OP},
    {"key", 3u, 1u, F_KEY},
    {"input", 5u, 1u, F_INPUT},
    {"budget", 6u, 1u, F_BUDGET},
};
static const Field BUDGET_FIELDS[] = {
    {"fuel", 4u, 1u, F_FUEL},
    {"depth", 5u, 1u, F_DEPTH},
    {"input_bytes", 11u, 1u, F_INPUT_BYTES},
    {"memory_bytes", 12u, 1u, F_MEMORY_BYTES},
    {"output_bytes", 12u, 1u, F_OUTPUT_BYTES},
    {"table_elements", 14u, 1u, F_TABLE_ELEMENTS},
};
static const Field STATE_FIELDS[] = {
    {"bytes", 5u, 1u, F_STATE_BYTES},
    {"revision", 8u, 1u, F_STATE_REVISION},
};
static const Field EXPECT_FIELDS[] = {
    {"output_schema_version", 21u, 1u, F_OUTPUT_SCHEMA_VERSION},
};

static int map_parse(Reader *r, const Field *fields, u32 nfields, Ctx *ctx);

static int text_field_eq(Reader *r, const char *lit, u32 lit_len, u32 detail) {
    u32 off;
    u32 len;
    if (!text_span(r, &off, &len)) return 0;
    if (!utf8_ok(r->b + off, len)) return fail(D_BAD_UTF8);
    if (len != lit_len || !eq_bytes(r->b + off, lit, lit_len)) return fail(detail);
    return 1;
}

static int uuid_field(Reader *r, u32 nonzero) {
    u32 off;
    u32 len;
    if (!text_span(r, &off, &len)) return 0;
    if (!utf8_ok(r->b + off, len)) return fail(D_BAD_UTF8);
    if (!uuid_ok(r->b + off, len, nonzero)) return fail(D_BAD_UUID);
    return 1;
}

static int field_value(Reader *r, u32 tag, Ctx *ctx) {
    u64 v = 0ull;
    u32 off;
    u32 len;
    switch (tag) {
        case F_V:
            return uint_field(r, 1ull, 1ull, D_BAD_V, &v);
        case F_KIND:
            return text_field_eq(r, "dispatch", 8u, D_BAD_KIND);
        case F_HARNESS:
            return map_parse(r, HARNESS_FIELDS, (u32)(sizeof(HARNESS_FIELDS) / sizeof(HARNESS_FIELDS[0])), ctx);
        case F_ASSOC:
            return map_parse(r, ASSOC_FIELDS, (u32)(sizeof(ASSOC_FIELDS) / sizeof(ASSOC_FIELDS[0])), ctx);
        case F_CALL:
            return map_parse(r, CALL_FIELDS, (u32)(sizeof(CALL_FIELDS) / sizeof(CALL_FIELDS[0])), ctx);
        case F_STATE:
            return map_parse(r, STATE_FIELDS, (u32)(sizeof(STATE_FIELDS) / sizeof(STATE_FIELDS[0])), ctx);
        case F_EXPECT:
            return map_parse(r, EXPECT_FIELDS, (u32)(sizeof(EXPECT_FIELDS) / sizeof(EXPECT_FIELDS[0])), ctx);
        case F_BUILD_ID:
            return uuid_field(r, 0u);
        case F_ARTIFACT_ID:
            return uuid_field(r, 0u);
        case F_RUN_ID:
            ctx->has_run = 1u;
            return uuid_field(r, 0u);
        case F_FIBER_ID:
            return uuid_field(r, 0u);
        case F_EFFECT_ID:
            return uuid_field(r, 1u);
        case F_EPISODE_ID:
            return uuid_field(r, 0u);
        case F_HARNESS_ATTEMPT_ID:
            return uuid_field(r, 0u);
        case F_ABI:
            return text_field_eq(r, S1_ABI, S1_ABI_LEN, D_BAD_ABI);
        case F_FENCE:
            return uint_field(r, 0ull, UINT53_MAX, D_BAD_FENCE, &ctx->fence);
        case F_ATTEMPT:
            return uint_field(r, 1ull, UINT53_MAX, D_BAD_ATTEMPT, &ctx->attempt);
        case F_GENERATION:
            ctx->has_generation = 1u;
            return uint_field(r, 0ull, UINT53_MAX, D_BAD_GENERATION, &v);
        case F_OP:
            if (!text_span(r, &off, &len)) return 0;
            if (!utf8_ok(r->b + off, len)) return fail(D_BAD_UTF8);
            if (len < 1u || len > 128u) return fail(D_BAD_OP);
            ctx->op_off = off;
            ctx->op_len = len;
            return 1;
        case F_KEY:
            if (!text_span(r, &off, &len)) return 0;
            if (!utf8_ok(r->b + off, len)) return fail(D_BAD_UTF8);
            if (!key_ok(r->b + off, len)) return fail(D_BAD_KEY);
            return 1;
        case F_INPUT:
            if (!bytes_span(r, &off, &len)) return 0;
            if ((u64)len > (u64)DOC_LIMIT) return fail(D_DOC_TOO_LARGE);
            ctx->in_off = off;
            ctx->in_len = len;
            return 1;
        case F_BUDGET:
            return map_parse(r, BUDGET_FIELDS, (u32)(sizeof(BUDGET_FIELDS) / sizeof(BUDGET_FIELDS[0])), ctx);
        case F_FUEL:
            return uint_field(r, 1ull, FUEL_MAX, D_BAD_FUEL, &v);
        case F_DEPTH:
            return uint_field(r, 1ull, 1ull, D_BAD_DEPTH, &v);
        case F_INPUT_BYTES:
            return uint_field(r, 1ull, INPUT_BYTES_MAX, D_BAD_INPUT_BYTES, &ctx->input_bytes);
        case F_MEMORY_BYTES:
            return uint_field(r, 1ull, MEMORY_BYTES_MAX, D_BAD_MEMORY_BYTES, &v);
        case F_OUTPUT_BYTES:
            return uint_field(r, 1ull, OUTPUT_BYTES_MAX, D_BAD_OUTPUT_BYTES, &v);
        case F_TABLE_ELEMENTS:
            return uint_field(r, 0ull, TABLE_MAX, D_BAD_TABLE, &v);
        case F_STATE_BYTES:
            if (!bytes_span(r, &off, &len)) return 0;
            if ((u64)len > STATE_BYTES_MAX) return fail(D_BAD_STATE_BYTES);
            return 1;
        case F_STATE_REVISION:
            return uint_field(r, 0ull, UINT53_MAX, D_BAD_STATE_REVISION, &v);
        case F_OUTPUT_SCHEMA_VERSION:
            return uint_field(r, 1ull, 1ull, D_BAD_EXPECT, &v);
        default:
            return fail(D_INTERNAL);
    }
}

static int map_parse(Reader *r, const Field *fields, u32 nfields, Ctx *ctx) {
    u32 major;
    u64 arg;
    if (!head(r, &major, &arg)) return 0;
    if (major != 5u) return fail(D_NOT_MAP);
    if (arg > (u64)nfields) return fail(D_BAD_MAP_SIZE);
    u32 count = (u32)arg;
    u32 i = 0u;
    for (u32 k = 0u; k < count; k++) {
        u32 koff;
        u32 klen;
        if (!text_span(r, &koff, &klen)) return 0;
        if (!utf8_ok(r->b + koff, klen)) return fail(D_BAD_UTF8);
        for (;;) {
            if (i >= nfields) return fail(D_UNKNOWN_KEY);
            const Field *f = &fields[i];
            if ((u32)f->name_len == klen && eq_bytes(r->b + koff, f->name, klen)) break;
            if (f->required != 0u) return fail(D_UNKNOWN_KEY);
            i++;
        }
        if (!field_value(r, fields[i].tag, ctx)) return 0;
        i++;
    }
    for (; i < nfields; i++) {
        if (fields[i].required != 0u) return fail(D_MISSING_FIELD);
    }
    return 1;
}

/* ------------------------------------------------------------------------- */
/* Entry point                                                               */
/* ------------------------------------------------------------------------- */

__attribute__((export_name("step")))
u32 step(u32 in_ptr, u32 in_len) {
    const u8 *in = (const u8 *)(unsigned long)in_ptr;
    Ctx ctx;

    ctx.op_off = 0u;
    ctx.op_len = 0u;
    ctx.in_off = 0u;
    ctx.in_len = 0u;
    ctx.input_bytes = 0ull;
    ctx.attempt = 0ull;
    ctx.fence = 0ull;
    ctx.has_run = 0u;
    ctx.has_generation = 0u;
    g_detail = 0u;

    if (in_len == 0u) return fail_response(D_EMPTY);
    if (in_len > DOC_LIMIT) return fail_response(D_DOC_TOO_LARGE);

    Reader r;
    r.b = in;
    r.n = in_len;
    r.pos = 0u;
    if (!map_parse(&r, TOP_FIELDS, (u32)(sizeof(TOP_FIELDS) / sizeof(TOP_FIELDS[0])), &ctx)) {
        /* A failed parse always records a detail; no detail means the encoder
         * state itself is inconsistent, which fails closed as ABI `err`. */
        if (g_detail == 0u) return reply_internal();
        return fail_response(g_detail);
    }
    if (r.pos != r.n) return fail_response(D_TRAILING);

    if (ctx.has_run != ctx.has_generation) return fail_response(D_BAD_PAIR);
    if (ctx.fence > ctx.attempt) return fail_response(D_BAD_FENCE);
    if ((u64)in_len > ctx.input_bytes) return fail_response(D_DOC_OVER_BUDGET);

    /* G6 baseline + revision 2 test probe ops. Probe ops are test-semantics
     * only; the request (including call.input) is fully validated first. */
    u32 op_invoke = (ctx.op_len == 6u && eq_bytes(in + ctx.op_off, "invoke", 6u));
    u32 op_unknown = (ctx.op_len == 10u && eq_bytes(in + ctx.op_off, "g6.unknown", 10u));
    u32 op_trap = (ctx.op_len == 7u && eq_bytes(in + ctx.op_off, "g6.trap", 7u));
    u32 op_denied = (ctx.op_len == 9u && eq_bytes(in + ctx.op_off, "g6.denied", 9u));
    if (!(op_invoke || op_unknown || op_trap || op_denied)) {
        return refused_response(D_UNSUPPORTED_OP);
    }
    if (ctx.in_len != 8u) return fail_response(D_BAD_INPUT_LEN);
    u64 n = 0ull;
    for (u32 i = 0u; i < 8u; i++) n = (n << 8) | (u64)in[ctx.in_off + i];
    if (n > UINT53_MAX) return fail_response(D_INPUT_OVER_UINT53);
    if (op_unknown) return unknown_response();
    if (op_trap) trap();
    if (op_denied) return reply_denied();
    return ok_response(n);
}
