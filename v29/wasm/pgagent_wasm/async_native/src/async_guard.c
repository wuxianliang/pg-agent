/*
 * PostgreSQL boundary for the G9-2 asynchronous execution set.
 *
 * The C shim owns PG_FUNCTION_ARGS, PG_TRY/PG_CATCH and ereport. It never
 * inspects guest memory. Only C retains the registered root snapshot between
 * polls. No SPI connection, portal or additional active snapshot crosses a
 * Rust poll. Errors leave via PostgreSQL after releasing the Rust future.
 */
#include "postgres.h"
#include "fmgr.h"
#include "utils/builtins.h"
#include "utils/fmgrprotos.h"
#include "varatt.h"
#include "executor/spi.h"
#include "catalog/pg_type.h"
#include "catalog/namespace.h"
#include "catalog/pg_class.h"
#include "catalog/pg_namespace.h"
#include "access/xact.h"
#include "miscadmin.h"
#include "utils/resowner.h"
#include "utils/snapmgr.h"
#include "utils/uuid.h"
#include "utils/acl.h"
#include "utils/lsyscache.h"
#include "utils/rls.h"
#include "utils/syscache.h"
#include "utils/timeout.h"
#include "utils/timestamp.h"
#include "storage/lmgr.h"
#include "utils/jsonb.h"
#include "portability/instr_time.h"
#include "utils/fmgrprotos.h"
#include "utils/guc.h"

PG_MODULE_MAGIC;

#define ASYNC_FIELD_MAX (64 * 1024)
#define ASYNC_RESPONSE_MAX (5 + ASYNC_FIELD_MAX)
#define ASYNC_TURN_MAX (12 + ASYNC_FIELD_MAX)
#define ASYNC_VECTOR_HEADER 28
_Static_assert(ASYNC_TURN_MAX >= 12 + 65536, "child turn buffer must carry 64KiB payload");
#define ASYNC_SHA256_BYTES 32
#define ASYNC_BINDING_HEADER (UUID_LEN + ASYNC_SHA256_BYTES)
#define ASYNC_CHILD_HEADER (4 + 3 * UUID_LEN + ASYNC_SHA256_BYTES)
#define ASYNC_MAX_CHILD_PINS 4
#define ASYNC_PHASE_CHILD_RETURN 0xF2
enum AsyncTurn { ASYNC_DONE = 0, ASYNC_RETRY = 1, ASYNC_YIELD = 2, ASYNC_QUERY = 3, ASYNC_CHILD = 4 };

extern void *v29_async_start(const unsigned char *request, size_t request_len, uint64 query_handle, uint8 child_mode, uint32 grain);
extern int v29_async_poll(void *handle, unsigned char *out, size_t capacity,
                          size_t *written, uint64 *ticket, uint8 *phase, uint8 *depth);
extern int v29_async_child_start(void *handle, const unsigned char *digest_hex, size_t digest_hex_len,
                                 uint64 generation, uint64 query_handle, const unsigned char *payload, size_t payload_len);
extern int v29_async_fuel_stats(void *handle, uint64 *before, uint64 *after);
extern int v29_async_complete(void *handle, uint64 ticket, const unsigned char *bytes, size_t len);
extern int v29_async_drop(void *handle);

PG_FUNCTION_INFO_V1(_execute_async_step_native_wrapper);
PG_FUNCTION_INFO_V1(_read_async_exec_diag_wrapper);
PG_FUNCTION_INFO_V1(_execute_async_child_step_native_wrapper);
PG_FUNCTION_INFO_V1(_execute_async_vector_probe_wrapper);

/* Backend-local, nontransactional, fixed numbers only. No guest material,
 * strings, references, or persistent rows survive through this slot. */
typedef struct AsyncDiagnostic {
    int32 key;
    uint64 xid;
    uint32 polls;
    uint64 prepare_us;
    uint64 max_poll_us;
    uint32 root_retries;
    uint32 pause_at_poll;
    uint32 mark_at_poll;
    uint32 fault_at_poll;
    uint32 max_depth;
    uint32 child_pushed;
    uint32 child_completed;
    uint32 child_refused;
    uint32 child_retries;
    uint64 attempt;
    uint64 fuel_before_child;
    uint64 fuel_after_child;
    bool peer_cancel;
    int sqlstate;
    bool finished;
    bool succeeded;
} AsyncDiagnostic;

static AsyncDiagnostic diag;

static bool
is_probe_principal(void)
{
    Oid role = get_role_oid("v29_g9_qual_diag", true);
    return OidIsValid(role) && GetSessionUserId() == role &&
           is_member_of_role(role, get_role_oid("v29_wasm_executor", false));
}

Datum
_read_async_exec_diag_wrapper(PG_FUNCTION_ARGS)
{
    int32 key = PG_GETARG_INT32(0);
    char text[1024];
    char state[6];
    if (!is_probe_principal())
        ereport(ERROR, (errcode(ERRCODE_INSUFFICIENT_PRIVILEGE),
                        errmsg("async diagnostics require a qualification principal")));
    if (key < 1000000000 || key != diag.key)
        PG_RETURN_NULL();
    memcpy(state, unpack_sql_state(diag.sqlstate), sizeof(state));
    snprintf(text, sizeof(text),
             "{\"case\":%d,\"pid\":%d,\"xid\":" UINT64_FORMAT ",\"native_entered\":1,"
              "\"prepare_us\":" UINT64_FORMAT ",\"polls\":%u,\"max_poll_us\":" UINT64_FORMAT ",\"root_retries\":%u,"
              "\"mark_at_poll\":%u,\"fault_at_poll\":%u,\"peer_cancel\":%s,"
              "\"pause_at_poll\":%u,\"max_depth\":%u,\"child_pushed\":%u,\"child_completed\":%u,\"child_refused\":%u,\"child_retries\":%u,"
              "\"attempt\":" UINT64_FORMAT ",\"fuel_before_child\":" UINT64_FORMAT ",\"fuel_after_child\":" UINT64_FORMAT ","
              "\"terminal\":%s,\"succeeded\":%s,\"sqlstate\":\"%s\"}",
              key, MyProcPid, diag.xid, diag.prepare_us, diag.polls, diag.max_poll_us, diag.root_retries,
              diag.mark_at_poll, diag.fault_at_poll, diag.peer_cancel ? "true" : "false",
              diag.pause_at_poll, diag.max_depth, diag.child_pushed, diag.child_completed, diag.child_refused, diag.child_retries,
              diag.attempt, diag.fuel_before_child, diag.fuel_after_child,
              diag.finished ? "true" : "false", diag.succeeded ? "true" : "false", state);
    PG_RETURN_DATUM(DirectFunctionCall1(jsonb_in, CStringGetDatum(text)));
}

static int32
probe_case_key(void)
{
    const char *val;
    uint64 key = 0;
    /* Ignore the opt-in entirely for ordinary executor principals. */
    if (!is_probe_principal())
        return 0;
    val = GetConfigOption("pgagent_wasm.g9_probe_case", true, false);
    if (val == NULL || val[0] == '\0')
        return 0;
    if (strlen(val) != 10)
        goto invalid;
    for (int i = 0; i < 10; i++)
    {
        if (val[i] < '0' || val[i] > '9')
            goto invalid;
        key = 10*key + (uint64) (val[i]-'0');
    }
    if (key >= 1000000000 && key <= PG_INT32_MAX && IsTransactionBlock())
        return (int32) key;
invalid:
    ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("invalid async diagnostics case")));
    return 0;
}

typedef enum ProbeMode {
    PROBE_PAUSE = 0, PROBE_OBSERVE, PROBE_PG_ERROR, PROBE_CANCEL_COPY_ERROR, PROBE_PAUSE_CHILD, PROBE_PG_ERROR_CHILD
} ProbeMode;

/* Called only for the authenticated role with an explicit case key. */
static ProbeMode
probe_mode(void)
{
    const char *mode = GetConfigOption("pgagent_wasm.g9_probe_mode", true, false);
    if (mode == NULL || mode[0] == '\0' || strcmp(mode, "pause") == 0)
        return PROBE_PAUSE;
    if (strcmp(mode, "observe_root") == 0)
        return PROBE_OBSERVE;
    if (strcmp(mode, "pg_error_root") == 0)
        return PROBE_PG_ERROR;
    if (strcmp(mode, "cancel_copy_error_root") == 0)
        return PROBE_CANCEL_COPY_ERROR;
    if (strcmp(mode, "pause_child") == 0)
        return PROBE_PAUSE_CHILD;
    if (strcmp(mode, "pg_error_child") == 0)
        return PROBE_PG_ERROR_CHILD;
    ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("invalid async diagnostics mode")));
    return PROBE_PAUSE;
}

static void
pause_root_yield(int32 key, TimestampTz root_deadline)
{
    TimestampTz now = GetCurrentTimestamp();
    TimestampTz cutoff = Min(root_deadline, now + INT64CONST(800000));
    TimestampTz prior = get_timeout_active(LOCK_TIMEOUT) ? get_timeout_finish_time(LOCK_TIMEOUT) : DT_NOEND;
    bool armed;
    if (get_timeout_active(STATEMENT_TIMEOUT))
        cutoff = Min(cutoff, get_timeout_finish_time(STATEMENT_TIMEOUT));
    if (now >= cutoff || get_timeout_indicator(LOCK_TIMEOUT, false))
        ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("async qualification handshake has no remaining time")));
    armed = cutoff < prior;
    if (get_timeout_indicator(LOCK_TIMEOUT, false))
        ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("async qualification handshake pending lock timeout")));
    if (armed)
        enable_timeout_at(LOCK_TIMEOUT, cutoff);
    PG_TRY();
    {
        DirectFunctionCall2(pg_advisory_xact_lock_int4, Int32GetDatum(key), Int32GetDatum(91));
        DirectFunctionCall2(pg_advisory_xact_lock_int4, Int32GetDatum(key), Int32GetDatum(92));
        CHECK_FOR_INTERRUPTS();
    }
    PG_FINALLY();
    {
        if (armed)
        {
            disable_timeout(LOCK_TIMEOUT, false);
            if (prior != DT_NOEND)
                enable_timeout_at(LOCK_TIMEOUT, prior);
        }
    }
    PG_END_TRY();
}


static bytea *
bound_bytes(const unsigned char *bytes, Size len)
{
    bytea *value = (bytea *) palloc(VARHDRSZ + len);
    SET_VARSIZE(value, VARHDRSZ + len);
    memcpy(VARDATA(value), bytes, len);
    return value;
}

static uint32
network_u32(const unsigned char *bytes)
{
    return ((uint32) bytes[0] << 24) | ((uint32) bytes[1] << 16) |
           ((uint32) bytes[2] << 8) | (uint32) bytes[3];
}

/* The caller holds the authorization locks. Use a fresh snapshot for this
 * read instead of the root data snapshot. MATERIALIZED ensures one decision;
 * the hash covers the whole trusted SQL gate, including approval and epoch.
 * In addition to the pin comparison independently bind the component bytes
 * before the first Rust poll (component is NULL only on repeated checks). */
static void
recheck_authorization(pg_uuid_t *admission, bytea *digest, bytea *component)
{
    Oid types[3] = { UUIDOID, BYTEAOID, BYTEAOID };
    Datum values[3] = { UUIDPGetDatum(admission), PointerGetDatum(digest), (Datum) 0 };
    char nulls[3] = {' ', ' ', 'n'};
    SPIPlanPtr plan;
    Datum rr;
    bool isnull, ok;

    if (component != NULL)
    {
        values[2] = PointerGetDatum(component);
        nulls[2] = ' ';
    }
    if (SPI_connect() != SPI_OK_CONNECT)
        elog(ERROR, "async authorization SPI connect failed");
    plan = SPI_prepare(
        "WITH checked(gate) AS MATERIALIZED (SELECT pgagent_wasm.async_admission_gate($1)) "
        "SELECT (gate ->> 'status') = 'admitted' "
        "AND pg_catalog.sha256(pg_catalog.convert_to(gate::text, 'UTF8')) = $2 "
        "AND ($3 IS NULL OR gate ->> 'artifact_digest' = pg_catalog.encode(pg_catalog.sha256($3), 'hex')) "
        "FROM checked", 3, types);
    /* VOLATILE SQL may use a fresh nested command snapshot at RC. Do not
     * execute this decision through the read-only root-data plan. */
    if (plan == NULL || SPI_execute_snapshot(plan, values, nulls, GetLatestSnapshot(),
                                             InvalidSnapshot, false, false, 1) != SPI_OK_SELECT ||
        SPI_processed != 1 || SPI_tuptable == NULL)
        elog(ERROR, "async authorization lookup failed");
    rr = SPI_getbinval(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 1, &isnull);
    ok = !isnull && DatumGetBool(rr);
    if (SPI_finish() != SPI_OK_FINISH)
        elog(ERROR, "async authorization SPI finish failed");
    if (!ok)
        ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE),
                        errmsg("async native authorization no longer matches")));
}

/* Role lookup is tied to the reviewed registration and local principal. */
static Oid
query_role(void)
{
    Datum value;
    bool isnull;
    Oid role;
    if (SPI_connect() != SPI_OK_CONNECT)
        elog(ERROR, "async query qualification SPI connect failed");
    if (SPI_execute("SELECT (pgagent_wasm._async_query_qualification() ->> 'role_oid')::oid",
                    false, 1) != SPI_OK_SELECT || SPI_processed != 1 || SPI_tuptable == NULL)
        elog(ERROR, "async query qualification lookup failed");
    value = SPI_getbinval(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 1, &isnull);
    role = isnull ? InvalidOid : DatumGetObjectId(value);
    if (SPI_finish() != SPI_OK_FINISH)
        elog(ERROR, "async query qualification SPI finish failed");
    return role;
}

static void
lock_query_relation(Oid role)
{
    Oid schema = get_namespace_oid("g7_query_fixture", false);
    Oid relation = get_relname_relid("scoped_rows", schema);
    HeapTuple tuple;
    Form_pg_class rel;
    bool valid;
    if (!OidIsValid(role) || !OidIsValid(relation) || superuser_arg(role) ||
        has_bypassrls_privilege(role) || !row_security)
        elog(ERROR, "async query role or relation is not eligible");
    LockRelationOid(relation, AccessShareLock);
    tuple = SearchSysCache1(RELOID, ObjectIdGetDatum(relation));
    if (!HeapTupleIsValid(tuple))
        elog(ERROR, "async query relation disappeared");
    rel = (Form_pg_class) GETSTRUCT(tuple);
    valid = rel->relnamespace == schema && rel->relkind == RELKIND_RELATION &&
            rel->relrowsecurity && rel->relforcerowsecurity &&
            !has_privs_of_role(role, rel->relowner);
    ReleaseSysCache(tuple);
    tuple = SearchSysCache1(NAMESPACEOID, ObjectIdGetDatum(schema));
    if (!HeapTupleIsValid(tuple))
        elog(ERROR, "async query schema disappeared");
    valid = valid && !has_privs_of_role(role, ((Form_pg_namespace) GETSTRUCT(tuple))->nspowner);
    ReleaseSysCache(tuple);
    if (!valid || get_relname_relid("scoped_rows", schema) != relation)
        elog(ERROR, "async query requires the forced-RLS fixture under a non-owner role");
}

static void
write_u32(unsigned char *buffer, uint32 value)
{
    buffer[0] = (unsigned char) (value >> 24);
    buffer[1] = (unsigned char) (value >> 16);
    buffer[2] = (unsigned char) (value >> 8);
    buffer[3] = (unsigned char) value;
}

static Size
service_query(const unsigned char *input, Size input_len, unsigned char *out, Snapshot root,
              Oid role, TimestampTz root_deadline, bytea *pin_digest)
{
    static const char statement[] = "SELECT r.row_id, r.value FROM g7_query_fixture.scoped_rows AS r WHERE r.owner_key = $1 AND r.row_id > $2 ORDER BY r.row_id";
    Oid types[2] = { INT4OID, INT4OID };
    Datum values[2];
    Oid saved_uid;
    int saved_sec;
    Snapshot active = GetActiveSnapshot();
    uint64 rows = 0;
    Size length = 0;
    TimestampTz now, end, outer = DT_NOEND;
    bool armed = false;
    bytea *params;
    char snapshot_digest[65];

    if (input_len != 9 || input[0] != 1 || !OidIsValid(role))
        elog(ERROR, "async query parameter or qualification is invalid");
    values[0] = Int32GetDatum((int32) network_u32(input+1));
    values[1] = Int32GetDatum((int32) network_u32(input+5));
    params = bound_bytes(input, input_len);
    now = GetCurrentTimestamp();
    if (get_timeout_active(STATEMENT_TIMEOUT))
        outer = get_timeout_finish_time(STATEMENT_TIMEOUT);
    end = Min(root_deadline, Min(outer, now + INT64CONST(80000)));
    CHECK_FOR_INTERRUPTS();
    if (now >= end)
        ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("async query deadline already reached")));
    GetUserIdAndSecContext(&saved_uid, &saved_sec);
    if (end < outer)
    {
        if (get_timeout_indicator(STATEMENT_TIMEOUT, false))
            ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("async query with pending statement timeout")));
        enable_timeout_at(STATEMENT_TIMEOUT, end);
        armed = true;
    }
    PG_TRY();
    {
        SPIPlanPtr plan;
        TupleDesc desc;
        char *snapshot_text;
        lock_query_relation(role);
        if (SPI_connect() != SPI_OK_CONNECT)
            elog(ERROR, "async query SPI connect failed");
        plan = SPI_prepare("SELECT pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(pg_catalog.pg_current_snapshot()::text, 'UTF8')), 'hex')", 0, NULL);
        if (plan == NULL || SPI_execute_snapshot(plan, NULL, NULL, root, InvalidSnapshot, true, false, 1) != SPI_OK_SELECT ||
            SPI_processed != 1 || SPI_tuptable == NULL)
            elog(ERROR, "async query snapshot identity unavailable");
        snapshot_text = SPI_getvalue(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 1);
        if (snapshot_text == NULL || strlen(snapshot_text) != sizeof(snapshot_digest)-1)
            elog(ERROR, "async query snapshot identity is malformed");
        memcpy(snapshot_digest, snapshot_text, sizeof(snapshot_digest));
        SetUserIdAndSecContext(role, saved_sec | SECURITY_LOCAL_USERID_CHANGE);
        plan = SPI_prepare(statement, 2, types);
        if (plan == NULL || SPI_execute_snapshot(plan, values, NULL, root, InvalidSnapshot, true, false, 3) != SPI_OK_SELECT ||
            SPI_tuptable == NULL)
            elog(ERROR, "async qualified query did not return rows");
        rows = SPI_processed;
        if (rows > 2)
            ereport(ERROR, (errcode(ERRCODE_PROGRAM_LIMIT_EXCEEDED), errmsg("async query result exceeds row or byte cap")));
        desc = SPI_tuptable->tupdesc;
        if (desc->natts != 2 || TupleDescAttr(desc, 0)->atttypid != INT4OID ||
            TupleDescAttr(desc, 1)->atttypid != INT4OID)
            elog(ERROR, "async query row codec drifted");
        out[0] = 1;
        write_u32(out+1,(uint32) rows);
        length = 5;
        for (uint64 i=0; i<rows; ++i)
        {
            for (int col=1; col<=2; ++col)
            {
                bool nil;
                Datum v = SPI_getbinval(SPI_tuptable->vals[i],desc,col,&nil);
                if (nil)
                    elog(ERROR, "async query returned null column");
                write_u32(out+length, (uint32) DatumGetInt32(v));
                length += 4;
            }
        }
        if (SPI_finish() != SPI_OK_FINISH)
            elog(ERROR, "async query SPI finish failed");
        CHECK_FOR_INTERRUPTS();
        if (GetCurrentTimestamp() >= end)
            ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("async query deadline reached")));
    }
    PG_FINALLY();
    {
        SetUserIdAndSecContext(saved_uid, saved_sec);
        if (armed)
        {
            disable_timeout(STATEMENT_TIMEOUT, false);
            if (outer != DT_NOEND)
                enable_timeout_at(STATEMENT_TIMEOUT, outer);
        }
    }
    PG_END_TRY();
    CHECK_FOR_INTERRUPTS();
    if (GetActiveSnapshot() != active)
        elog(ERROR, "async query active snapshot was not restored");
    {
        Oid audit_types[5] = { BYTEAOID, TEXTOID, BYTEAOID, BYTEAOID, INT4OID };
        Datum audit_values[5] = { PointerGetDatum(pin_digest), CStringGetTextDatum(snapshot_digest),
                                  PointerGetDatum(params), PointerGetDatum(bound_bytes(out,length)), Int32GetDatum((int32) rows) };
        if (SPI_connect() != SPI_OK_CONNECT)
            elog(ERROR, "async query audit SPI connect failed");
        if (SPI_execute_with_args("SELECT pgagent_wasm._async_record_query($1,$2,$3,$4,$5)", 5,
                                  audit_types,audit_values,NULL,false,1) != SPI_OK_SELECT || SPI_processed != 1)
            elog(ERROR, "async query audit is absent");
        if (SPI_finish() != SPI_OK_FINISH)
            elog(ERROR, "async query audit SPI finish failed");
    }
    return length;
}

typedef enum PgTurn {
    PG_ENTER, PG_BOUNDARY, PG_PAUSE_ROOT, PG_MARK_ROOT, PG_FAULT_ROOT,
    PG_QUERY, PG_CHILD_ENTER, PG_CHILD_RETURN, PG_FINISH, PG_PAUSE_CHILD
} PgTurn;
typedef enum CancelLabel { CANCEL_UNSPECIFIED, CANCEL_STATEMENT, CANCEL_USER } CancelLabel;

typedef struct AsyncPgFrame
{
    pg_uuid_t admission;
    bytea *pin_digest;
    bytea *component;
    Snapshot caller_snapshot;
    Snapshot root_snapshot;
    Oid query_role;
    Oid user_id;
    int sec_context;
    MemoryContext context;
    ResourceOwner owner;
    int nest;
    TimestampTz deadline;
    const unsigned char *query_input;
    Size query_input_len;
    unsigned char *query_result;
    Size result_len;
    bool queried;
    int32 probe_key;
    ProbeMode probe_mode;
    bool probe_copy_fault_entered;
    bool child_mode;
    uint8 active_depth;
    pg_uuid_t parent_pin;
    unsigned char root_attempt[16];
    struct ChildRef { pg_uuid_t child_pin; pg_uuid_t edge; } child_refs[ASYNC_MAX_CHILD_PINS];
    int child_pins_count;
    int last_child_index;
    const unsigned char *child_input;
    Size child_input_len;
    char child_digest_hex[65];
    uint64 child_generation;
    bool fuel_sample_pending;
    int vector_kind;
    uint32 vector_grain;
    int first_sqlstate;
    int cleanup_sqlstate;
    CancelLabel cancel_label;
} AsyncPgFrame;

static void
check_boundary(AsyncPgFrame *frame)
{
    Oid current;
    int security;
    GetUserIdAndSecContext(&current, &security);
    if (CurrentMemoryContext != frame->context || CurrentResourceOwner != frame->owner ||
        GetCurrentTransactionNestLevel() != frame->nest || !ActiveSnapshotSet() ||
        GetActiveSnapshot() != frame->caller_snapshot || current != frame->user_id ||
        security != frame->sec_context)
        elog(ERROR, "async execution PG boundary drifted");
}

/* Keep sigsetjmp strictly on the PG side. On failure only a fixed status
 * survives this call. Abort of the enclosing PG statement owns cleanup of
 * any unclosed SPI/resource-owner state. No Rust invocation from a protected
 * region or an ERROR recovery block. */

static bytea *
compute_gate_digest_bytea(const pg_uuid_t *admission)
{
    MemoryContext caller_context = CurrentMemoryContext;
    Oid types[1] = { UUIDOID };
    Datum values[1] = { UUIDPGetDatum((void *) admission) };
    char nulls[1] = {' '};
    Datum dv;
    bool isnull;
    bytea *raw, *out;
    SPIPlanPtr plan;
    if (SPI_connect() != SPI_OK_CONNECT)
        elog(ERROR, "async vector gate digest SPI connect failed");
    plan = SPI_prepare("SELECT pg_catalog.sha256(pg_catalog.convert_to(pgagent_wasm.async_admission_gate($1)::text, 'UTF8'))", 1, types);
    if (plan == NULL || SPI_execute_snapshot(plan, values, nulls, GetLatestSnapshot(),
                                             InvalidSnapshot, false, false, 1) != SPI_OK_SELECT ||
        SPI_processed != 1 || SPI_tuptable == NULL)
        elog(ERROR, "async vector gate digest query failed");
    dv = SPI_getbinval(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 1, &isnull);
    if (isnull)
        elog(ERROR, "async vector gate digest is null");
    raw = DatumGetByteaP(dv);
    if (VARSIZE_ANY_EXHDR(raw) != ASYNC_SHA256_BYTES)
        elog(ERROR, "async vector gate digest size drifted");
    /* SPI_getbinval points at SPI-owned tuple memory; allocate the durable
     * copy in the caller context before SPI_finish() releases the SPI
     * context. */
    out = (bytea *) MemoryContextAlloc(caller_context, VARHDRSZ + ASYNC_SHA256_BYTES);
    SET_VARSIZE(out, VARHDRSZ + ASYNC_SHA256_BYTES);
    memcpy(VARDATA(out), VARDATA_ANY(raw), ASYNC_SHA256_BYTES);
    if (SPI_finish() != SPI_OK_FINISH)
        elog(ERROR, "async vector gate digest SPI finish failed");
    return out;
}

static bool
spi_bool_query2(const char *sql, const pg_uuid_t *a, const pg_uuid_t *b)
{
    Oid types[2] = { UUIDOID, UUIDOID };
    Datum values[2] = { UUIDPGetDatum((void *) a), UUIDPGetDatum((void *) b) };
    char nulls[2] = {' ', ' '};
    SPIPlanPtr plan;
    Datum val;
    bool isnull, ok;
    if (SPI_connect() != SPI_OK_CONNECT)
        elog(ERROR, "async child SPI connect failed");
    plan = SPI_prepare(sql, 2, types);
    if (plan == NULL || SPI_execute_snapshot(plan, values, nulls, GetLatestSnapshot(),
                                             InvalidSnapshot, false, false, 2) != SPI_OK_SELECT ||
        SPI_processed != 1 || SPI_tuptable == NULL || SPI_tuptable->tupdesc == NULL ||
        SPI_tuptable->tupdesc->natts != 1 || TupleDescAttr(SPI_tuptable->tupdesc, 0)->atttypid != BOOLOID)
        elog(ERROR, "async child SPI check failed or ambiguous");
    val = SPI_getbinval(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 1, &isnull);
    ok = !isnull && DatumGetBool(val);
    if (SPI_finish() != SPI_OK_FINISH)
        elog(ERROR, "async child SPI finish failed");
    return ok;
}

static void
service_child_edge_lookup(AsyncPgFrame *frame)
{
    Oid types[3] = { UUIDOID, INT8OID, INT4OID };
    uint64 handle_u64 = 0;
    uint32 op_u32 = 0;
    Datum values[3];
    char nulls[3] = {' ', ' ', ' '};
    SPIPlanPtr plan;
    char *digest_text;
    Datum dv;
    bool isnull;
    int i;
    if (frame->child_input_len < 12 || frame->child_input_len - 12 > ASYNC_FIELD_MAX)
        ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("async child request frame is invalid")));
    for (i = 0; i < 8; i++)
        handle_u64 = (handle_u64 << 8) | (uint64) frame->child_input[i];
    for (i = 8; i < 12; i++)
        op_u32 = (op_u32 << 8) | (uint32) frame->child_input[i];
    if (handle_u64 == 0 || handle_u64 > 4294967295ULL)
        ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("async child handle is invalid")));
    values[0] = UUIDPGetDatum(&frame->parent_pin);
    values[1] = Int64GetDatum((int64) handle_u64);
    values[2] = Int32GetDatum((int32) op_u32);
    if (SPI_connect() != SPI_OK_CONNECT)
        elog(ERROR, "async child lookup SPI connect failed");
    plan = SPI_prepare("SELECT * FROM pgagent_wasm._async_child_edge_check($1, $2, $3)", 3, types);
    if (plan == NULL || SPI_execute_snapshot(plan, values, nulls, GetLatestSnapshot(),
                                             InvalidSnapshot, false, false, 2) != SPI_OK_SELECT ||
        SPI_processed != 1 || SPI_tuptable == NULL || SPI_tuptable->tupdesc == NULL ||
        SPI_tuptable->tupdesc->natts != 4 ||
        TupleDescAttr(SPI_tuptable->tupdesc, 0)->atttypid != TEXTOID ||
        TupleDescAttr(SPI_tuptable->tupdesc, 1)->atttypid != UUIDOID ||
        TupleDescAttr(SPI_tuptable->tupdesc, 2)->atttypid != UUIDOID ||
        TupleDescAttr(SPI_tuptable->tupdesc, 3)->atttypid != INT8OID)
        ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE), errmsg("async child edge lookup failed or ambiguous")));
    digest_text = SPI_getvalue(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 1);
    if (digest_text == NULL || strlen(digest_text) != 64)
        elog(ERROR, "async child artifact digest is malformed");
    memcpy(frame->child_digest_hex, digest_text, 64);
    frame->child_digest_hex[64] = '\0';
    for (i = 0; i < 64; i++)
    {
        char c = frame->child_digest_hex[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')))
            elog(ERROR, "async child artifact digest is not lowercase hex");
    }
    dv = SPI_getbinval(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 2, &isnull);
    if (isnull) elog(ERROR, "async child edge id is null");
    memcpy(&frame->child_refs[frame->child_pins_count].edge, DatumGetPointer(dv), UUID_LEN);
    dv = SPI_getbinval(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 3, &isnull);
    if (isnull) elog(ERROR, "async child pin id is null");
    memcpy(&frame->child_refs[frame->child_pins_count].child_pin, DatumGetPointer(dv), UUID_LEN);
    dv = SPI_getbinval(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 4, &isnull);
    if (isnull) elog(ERROR, "async child generation is null");
    if (DatumGetInt64(dv) <= 0)
        elog(ERROR, "async child generation is not positive");
    frame->child_generation = (uint64) DatumGetInt64(dv);
    if (SPI_finish() != SPI_OK_FINISH)
        elog(ERROR, "async child lookup SPI finish failed");
}

static void
format_uuid_text(const unsigned char data[16], char out[37])
{
    snprintf(out, 37,
             "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
             data[0], data[1], data[2], data[3], data[4], data[5], data[6], data[7],
             data[8], data[9], data[10], data[11], data[12], data[13], data[14], data[15]);
}

typedef struct { int kind; unsigned char bytes[16]; } LockOrderKey;

static int
compare_lock_order(const void *a, const void *b)
{
    const LockOrderKey *ka = (const LockOrderKey *) a;
    const LockOrderKey *kb = (const LockOrderKey *) b;
    if (ka->kind != kb->kind)
        return ka->kind < kb->kind ? -1 : 1;
    return memcmp(ka->bytes, kb->bytes, 16);
}

static void
spi_shared_lock_literal(const char *literal)
{
    Oid types[1] = { TEXTOID };
    Datum values[1];
    char nulls[1] = {' '};
    SPIPlanPtr plan;
    values[0] = CStringGetTextDatum(literal);
    if (SPI_connect() != SPI_OK_CONNECT)
        elog(ERROR, "async publish lock SPI connect failed");
    plan = SPI_prepare("SELECT pg_catalog.pg_advisory_xact_lock_shared(829051036, pg_catalog.hashtext($1::text COLLATE pg_catalog.\"C\"))", 1, types);
    if (plan == NULL || SPI_execute_snapshot(plan, values, nulls, GetLatestSnapshot(),
                                             InvalidSnapshot, false, false, 1) != SPI_OK_SELECT)
        elog(ERROR, "async publish shared lock failed");
    if (SPI_finish() != SPI_OK_FINISH)
        elog(ERROR, "async publish lock SPI finish failed");
}

static void
acquire_publish_shared_locks(AsyncPgFrame *frame)
{
    LockOrderKey keys[1 + 2 * ASYNC_MAX_CHILD_PINS];
    int n = 0, i;
    char lit[64], utxt[37];
    keys[n].kind = 0;
    memcpy(keys[n].bytes, frame->parent_pin.data, 16);
    n++;
    for (i = 0; i < frame->child_pins_count; i++)
    {
        keys[n].kind = 0;
        memcpy(keys[n].bytes, frame->child_refs[i].child_pin.data, 16);
        n++;
        keys[n].kind = 1;
        memcpy(keys[n].bytes, frame->child_refs[i].edge.data, 16);
        n++;
    }
    qsort(keys, n, sizeof(LockOrderKey), compare_lock_order);
    for (i = 0; i < n; i++)
    {
        if (i > 0 && keys[i].kind == keys[i-1].kind && memcmp(keys[i].bytes, keys[i-1].bytes, 16) == 0)
            continue;
        format_uuid_text(keys[i].bytes, utxt);
        snprintf(lit, sizeof(lit), "%s%s",
                 keys[i].kind == 0 ? "async_child_pin_row:" : "async_child_edge_lock:", utxt);
        spi_shared_lock_literal(lit);
    }
}

typedef struct TurnTimeoutGuard {
    TimestampTz outer;
    bool armed;
} TurnTimeoutGuard;

static void
timeout_guard_arm(TurnTimeoutGuard *g, TimestampTz root_deadline)
{
    TimestampTz now = GetCurrentTimestamp();
    g->outer = DT_NOEND;
    g->armed = false;
    if (get_timeout_active(STATEMENT_TIMEOUT))
        g->outer = get_timeout_finish_time(STATEMENT_TIMEOUT);
    if (g->outer == DT_NOEND || root_deadline < g->outer)
    {
        if (get_timeout_indicator(STATEMENT_TIMEOUT, false) || now >= root_deadline)
            ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("async root deadline reached")));
        enable_timeout_at(STATEMENT_TIMEOUT, root_deadline);
        g->armed = true;
    }
}

static void
timeout_guard_disarm(TurnTimeoutGuard *g)
{
    if (g->armed)
    {
        disable_timeout(STATEMENT_TIMEOUT, false);
        if (g->outer != DT_NOEND)
            enable_timeout_at(STATEMENT_TIMEOUT, g->outer);
        g->armed = false;
    }
}

static void
revalidate_child_refs(AsyncPgFrame *frame, int first, int last)
{
    int i;
    for (i = first; i < last; i++)
    {
        if (!spi_bool_query2("SELECT pgagent_wasm._async_child_revalidate($1, $2)",
                             &frame->child_refs[i].child_pin, &frame->child_refs[i].edge))
            ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE),
                            errmsg("async child pin revalidation failed")));
    }
}

static void
check_time_budget(const AsyncPgFrame *frame)
{
    CHECK_FOR_INTERRUPTS();
    if (GetCurrentTimestamp() >= frame->deadline)
        ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("async root deadline reached")));
}

static bool
run_pg_turn(AsyncPgFrame *frame, PgTurn turn)
{
    PG_TRY();
    {
        TurnTimeoutGuard turn_guard;
        timeout_guard_arm(&turn_guard, frame->deadline);
        PG_TRY();
        {
            check_time_budget(frame);
            check_boundary(frame);
            switch (turn)
        {
            case PG_ENTER:
                if (frame->vector_kind != 0)
                    frame->pin_digest = compute_gate_digest_bytea(&frame->admission);
                recheck_authorization(&frame->admission, frame->pin_digest, frame->component);
                if (frame->child_mode && !spi_bool_query2("SELECT pgagent_wasm._async_child_parent_pin_check($1, $2)",
                                                          &frame->admission, &frame->parent_pin))
                    ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE), errmsg("async child root pin refused at entry")));
                frame->query_role = query_role();
                /* Keep a registered snapshot, not an active SPI snapshot. */
                frame->root_snapshot = RegisterSnapshot(GetTransactionSnapshot());
                {
                    int32 key = probe_case_key();
                    if (key != 0)
                    {
                        uint64 xid;
                        frame->probe_mode = probe_mode();
                        xid = U64FromFullTransactionId(GetTopFullTransactionId());
                        if (diag.key == key || diag.xid == xid)
                            ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("async diagnostics case already used")));
                        memset(&diag, 0, sizeof(diag));
                        diag.key = key;
                        diag.xid = xid;
                        memcpy(&diag.attempt, frame->root_attempt, sizeof(uint64));
                        frame->probe_key = key;
                    }
                }
                break;
            case PG_BOUNDARY:
                if (frame->child_mode && frame->child_pins_count > 0)
                {
                    /* Fresh-snapshot revalidation on every outer boundary while
                     * child pins exist catches mid-child revocation promptly. */
                    recheck_authorization(&frame->admission, frame->pin_digest, NULL);
                    revalidate_child_refs(frame, 0, frame->child_pins_count);
                }
                break;
            case PG_PAUSE_ROOT:
                if (frame->probe_key == 0 || frame->probe_key != diag.key ||
                    (frame->probe_mode != PROBE_PAUSE && frame->probe_mode != PROBE_CANCEL_COPY_ERROR) ||
                    diag.pause_at_poll != 0)
                    elog(ERROR, "async diagnostics case mismatch");
                diag.pause_at_poll = diag.polls;
                frame->probe_copy_fault_entered = (frame->probe_mode == PROBE_CANCEL_COPY_ERROR);
                pause_root_yield(frame->probe_key, frame->deadline);
                break;
            case PG_MARK_ROOT:
                if (frame->probe_key == 0 || frame->probe_key != diag.key || frame->probe_mode != PROBE_OBSERVE || diag.mark_at_poll != 0)
                    elog(ERROR, "async diagnostics marker mismatch");
                /* No release handshake. A collision refuses immediately. */
                if (!DatumGetBool(DirectFunctionCall2(pg_try_advisory_xact_lock_int4,
                                                     Int32GetDatum(frame->probe_key), Int32GetDatum(93))))
                    ereport(ERROR, (errcode(ERRCODE_LOCK_NOT_AVAILABLE), errmsg("async diagnostics marker occupied")));
                diag.mark_at_poll = diag.polls;
                break;
            case PG_FAULT_ROOT:
                if (frame->probe_key == 0 || frame->probe_key != diag.key || diag.fault_at_poll != 0 ||
                    !((frame->probe_mode == PROBE_PG_ERROR && frame->active_depth == 1) ||
                      (frame->probe_mode == PROBE_PG_ERROR_CHILD && frame->active_depth == 2)))
                    elog(ERROR, "async diagnostics fault case mismatch");
                diag.fault_at_poll = diag.polls;
                /* Actual PG arithmetic ERROR, while the yielded execution is
                 * owned by the outer wrapper but no Rust stack is active. */
                (void) DirectFunctionCall2(int4div, Int32GetDatum(1), Int32GetDatum(0));
                elog(ERROR, "async diagnostics expected division error");
                break;
            case PG_CHILD_ENTER:
                if (!frame->child_mode || frame->child_pins_count >= ASYNC_MAX_CHILD_PINS)
                    elog(ERROR, "async child entry mode mismatch");
                recheck_authorization(&frame->admission, frame->pin_digest, NULL);
                if (!spi_bool_query2("SELECT pgagent_wasm._async_child_parent_pin_check($1, $2)",
                                     &frame->admission, &frame->parent_pin))
                    ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE), errmsg("async child root pin refused")));
                service_child_edge_lookup(frame);
                frame->child_pins_count++;
                break;
            case PG_CHILD_RETURN:
                if (!frame->child_mode || frame->last_child_index < 0 || frame->last_child_index >= frame->child_pins_count)
                    elog(ERROR, "async child return index mismatch");
                recheck_authorization(&frame->admission, frame->pin_digest, NULL);
                revalidate_child_refs(frame, frame->last_child_index, frame->last_child_index + 1);
                break;
            case PG_QUERY:
                recheck_authorization(&frame->admission, frame->pin_digest, NULL);
                if (frame->queried || !OidIsValid(frame->query_role) || query_role() != frame->query_role)
                    ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE),
                                    errmsg("async query qualification changed")));
                frame->queried = true;
                frame->result_len = service_query(frame->query_input, frame->query_input_len,
                                                  frame->query_result, frame->root_snapshot,
                                                  frame->query_role, frame->deadline, frame->pin_digest);
                break;
            case PG_PAUSE_CHILD:
                if (!frame->child_mode || frame->probe_key == 0 || frame->probe_key != diag.key ||
                    frame->probe_mode != PROBE_PAUSE_CHILD || diag.pause_at_poll != 0 || frame->active_depth != 2)
                    elog(ERROR, "async child diagnostics pause case mismatch");
                diag.pause_at_poll = diag.polls;
                pause_root_yield(frame->probe_key, frame->deadline);
                break;
            case PG_FINISH:
                recheck_authorization(&frame->admission, frame->pin_digest, NULL);
                if (frame->child_mode)
                {
                    acquire_publish_shared_locks(frame);
                    recheck_authorization(&frame->admission, frame->pin_digest, NULL);
                    if (!spi_bool_query2("SELECT pgagent_wasm._async_child_parent_pin_check($1, $2)",
                                         &frame->admission, &frame->parent_pin))
                        ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE), errmsg("async child root pin refused before publish")));
                    revalidate_child_refs(frame, 0, frame->child_pins_count);
                }
                if (frame->queried && query_role() != frame->query_role)
                    ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE),
                                    errmsg("async query qualification changed before return")));
                UnregisterSnapshot(frame->root_snapshot);
                break;
        }
            check_boundary(frame);
            check_time_budget(frame);
        }
        PG_FINALLY();
        {
            timeout_guard_disarm(&turn_guard);
        }
        PG_END_TRY();
    }
    PG_CATCH();
    {
        frame->first_sqlstate = geterrcode();
        /* Preserve SQLSTATE, and at most a known PG cancellation message.
         * No detail/context or statement text crosses the PG boundary. */
        PG_TRY();
        {
            MemoryContextSwitchTo(frame->context);
            if (frame->first_sqlstate == ERRCODE_QUERY_CANCELED)
            {
                ErrorData *edata;
                if (turn == PG_PAUSE_ROOT && frame->probe_copy_fault_entered)
                    ereport(ERROR, (errcode(ERRCODE_OUT_OF_MEMORY), errmsg("async probe injected error copying failure")));
                edata = CopyErrorData();
                if (edata->message != NULL && strcmp(edata->message, "canceling statement due to statement timeout") == 0)
                    frame->cancel_label = CANCEL_STATEMENT;
                else if (edata->message != NULL && strcmp(edata->message, "canceling statement due to user request") == 0)
                    frame->cancel_label = CANCEL_USER;
                FreeErrorData(edata);
            }
            FlushErrorState();
        }
        PG_CATCH();
        {
            /* No allocation, retry, or recursive cleanup after this point. */
            frame->cleanup_sqlstate = geterrcode();
        }
        PG_END_TRY();
    }
    PG_END_TRY();
    return frame->first_sqlstate == 0;
}

static Datum
execute_step_dispatch(PG_FUNCTION_ARGS, bool child_mode, bool vector_probe)
{
    AsyncPgFrame frame = {0};
    bytea *request;
    bytea *response;
    Size request_len;
    const unsigned char *request_bytes;
    uint32 component_len, input_len;
    size_t written = 0;
    uint64 ticket;
    void *handle = NULL;
    bool drop_failed = false;
    bool dropped_live_runtime = false;
    instr_time prepare_start, prepare_end;

    frame.child_mode = child_mode;
    frame.last_child_index = -1;
    frame.active_depth = 1;
    frame.fuel_sample_pending = false;
    frame.deadline = GetCurrentTimestamp() + INT64CONST(2000000);
    frame.context = CurrentMemoryContext;
    frame.owner = CurrentResourceOwner;
    frame.nest = GetCurrentTransactionNestLevel();
    GetUserIdAndSecContext(&frame.user_id, &frame.sec_context);
    if (PG_ARGISNULL(0))
        ereport(ERROR, (errcode(ERRCODE_NULL_VALUE_NOT_ALLOWED),
                        errmsg("async execution request is null")));
    request = PG_GETARG_BYTEA_PP(0);
    request_len = VARSIZE_ANY_EXHDR(request);
    const Size hdr_size = vector_probe ? ASYNC_VECTOR_HEADER : (child_mode ? ASYNC_CHILD_HEADER : ASYNC_BINDING_HEADER);
    if (request_len < hdr_size + 8 ||
        request_len > hdr_size + 8 + 2 * ASYNC_FIELD_MAX)
        ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE),
                        errmsg("async native request length is out of range")));
    if (XactIsoLevel != XACT_READ_COMMITTED || !ActiveSnapshotSet())
        ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE),
                        errmsg("async native execution requires a read committed snapshot")));
    frame.caller_snapshot = GetActiveSnapshot();
    request_bytes = (const unsigned char *) VARDATA_ANY(request);
    if (vector_probe)
    {
        uint32 vk, vg;
        if (!is_probe_principal())
            ereport(ERROR, (errcode(ERRCODE_INSUFFICIENT_PRIVILEGE), errmsg("async vector probe requires qualification principal")));
        if (!IsTransactionBlock())
            ereport(ERROR, (errcode(ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE), errmsg("async vector probe requires explicit transaction")));
        if (memcmp(request_bytes, "G9V3", 4) != 0)
            ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("async vector frame magic mismatch")));
        memcpy(frame.admission.data, request_bytes + 4, UUID_LEN);
        vk = network_u32(request_bytes + 20);
        vg = network_u32(request_bytes + 24);
        if (vk < 1 || vk > 7
            || ((vk == 3 || vk == 7) && (vg < 1 || vg > 4096))
            || (vk != 3 && vk != 7 && vg != 0))
            ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("async vector probe parameters invalid")));
        frame.vector_kind = (int) vk;
        frame.vector_grain = vg;
        request_bytes += hdr_size;
        request_len -= hdr_size;
    }
    else if (child_mode)
    {
        if (memcmp(request_bytes, "G9C2", 4) != 0)
            ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("async child frame magic mismatch")));
        memcpy(frame.admission.data, request_bytes + 4, UUID_LEN);
        memcpy(frame.parent_pin.data, request_bytes + 20, UUID_LEN);
        frame.pin_digest = bound_bytes(request_bytes + 36, ASYNC_SHA256_BYTES);
        memcpy(frame.root_attempt, request_bytes + 68, 16);
        request_bytes += ASYNC_CHILD_HEADER;
        request_len -= ASYNC_CHILD_HEADER;
    }
    else
    {
        memcpy(frame.admission.data, request_bytes, UUID_LEN);
        frame.pin_digest = bound_bytes(request_bytes + UUID_LEN, ASYNC_SHA256_BYTES);
        request_bytes += ASYNC_BINDING_HEADER;
        request_len -= ASYNC_BINDING_HEADER;
    }
    component_len = network_u32(request_bytes);
    input_len = network_u32(request_bytes + 4);
    if (component_len == 0 || component_len > ASYNC_FIELD_MAX || input_len > ASYNC_FIELD_MAX ||
        request_len != 8 + (Size) component_len + input_len)
        ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE),
                        errmsg("async native request frame is invalid")));
    frame.component = bound_bytes(request_bytes + 8, component_len);
    response = (bytea *) palloc(VARHDRSZ + ASYNC_TURN_MAX);
    frame.query_result = (unsigned char *) palloc(ASYNC_FIELD_MAX);

    if (!run_pg_turn(&frame, PG_ENTER))
        goto failed;
    if (frame.probe_key != 0)
        INSTR_TIME_SET_CURRENT(prepare_start);
    handle = v29_async_start(request_bytes, request_len, OidIsValid(frame.query_role) ? 1 : 0, frame.vector_kind != 0 ? (uint8)(1 + frame.vector_kind) : (frame.child_mode ? 1 : 0), frame.vector_grain);
    if (frame.probe_key != 0)
    {
        INSTR_TIME_SET_CURRENT(prepare_end);
        INSTR_TIME_SUBTRACT(prepare_end, prepare_start);
        diag.prepare_us = INSTR_TIME_GET_MICROSEC(prepare_end);
    }
    if (handle == NULL)
        goto failed;
    for (;;)
    {
        int turn;
        uint8 phase = 0, depth = 1;
        instr_time start, finish;
        if (!run_pg_turn(&frame, PG_BOUNDARY))
            goto failed;
        if (frame.probe_key != 0)
            INSTR_TIME_SET_CURRENT(start);
        turn = v29_async_poll(handle, (unsigned char *) VARDATA(response), ASYNC_TURN_MAX,
                              &written, &ticket, &phase, &depth);
        frame.active_depth = depth;
        if (frame.probe_key != 0 && depth > diag.max_depth)
            diag.max_depth = depth;
        if (frame.probe_key != 0)
        {
            INSTR_TIME_SET_CURRENT(finish);
            INSTR_TIME_SUBTRACT(finish, start);
            diag.max_poll_us = Max(diag.max_poll_us, (uint64) INSTR_TIME_GET_MICROSEC(finish));
            diag.polls++;
            if (turn == ASYNC_RETRY && depth == 1)
                diag.root_retries++;
            else if (turn == ASYNC_RETRY && depth > 1)
                diag.child_retries++;
        }
        if (frame.fuel_sample_pending)
        {
            uint64 fb = 0, fa = 0;
            if (frame.probe_key != 0 && v29_async_fuel_stats(handle, &fb, &fa) == ASYNC_DONE)
            {
                diag.fuel_before_child = fb;
                diag.fuel_after_child = fa;
            }
            frame.fuel_sample_pending = false;
        }
        if (!run_pg_turn(&frame, PG_BOUNDARY))
            goto failed;
        if (turn == ASYNC_DONE)
        {
            if (written < 5 || written > ASYNC_RESPONSE_MAX ||
                (Size) network_u32(((const unsigned char *) VARDATA(response)) + 1) + 5 != written)
            {
                frame.first_sqlstate = ERRCODE_PROTOCOL_VIOLATION;
                goto failed;
            }
            break;
        }
        if (turn == ASYNC_RETRY)
        {
            if (frame.child_mode && phase == ASYNC_PHASE_CHILD_RETURN)
            {
                frame.last_child_index = frame.child_pins_count - 1;
                if (frame.probe_key != 0)
                {
                    uint64 fb = 0, fa = 0;
                    if (v29_async_fuel_stats(handle, &fb, &fa) == ASYNC_DONE)
                        diag.fuel_before_child = fb;
                    frame.fuel_sample_pending = true;
                    diag.child_completed++;
                }
                if (!run_pg_turn(&frame, PG_CHILD_RETURN))
                    goto failed;
                continue;
            }
            if (frame.probe_key != 0 && phase == 2 && depth == 2 &&
                (frame.probe_mode == PROBE_PAUSE_CHILD || frame.probe_mode == PROBE_PG_ERROR_CHILD))
            {
                if (frame.probe_mode == PROBE_PAUSE_CHILD)
                {
                    if (diag.pause_at_poll == 0 && !run_pg_turn(&frame, PG_PAUSE_CHILD))
                        goto failed;
                }
                else
                {
                    if (diag.fault_at_poll == 0 && !run_pg_turn(&frame, PG_FAULT_ROOT))
                        goto failed;
                }
                continue;
            }
            if (frame.probe_key != 0 && phase == 2 && depth == 1 &&
                (frame.probe_mode == PROBE_OBSERVE || frame.probe_mode == PROBE_PAUSE ||
                 frame.probe_mode == PROBE_CANCEL_COPY_ERROR || frame.probe_mode == PROBE_PG_ERROR))
            {
                switch (frame.probe_mode)
                {
                    case PROBE_OBSERVE:
                        if (diag.mark_at_poll == 0 && !run_pg_turn(&frame, PG_MARK_ROOT))
                            goto failed;
                        break;
                    case PROBE_PAUSE:
                    case PROBE_CANCEL_COPY_ERROR:
                        if (diag.pause_at_poll == 0 && !run_pg_turn(&frame, PG_PAUSE_ROOT))
                            goto failed;
                        break;
                    case PROBE_PG_ERROR:
                        if (!run_pg_turn(&frame, PG_FAULT_ROOT))
                            goto failed;
                        break;
                    default:
                        break;
                }
            }
            continue;
        }
        if (turn == ASYNC_CHILD)
        {
            if (!frame.child_mode || written < 12 || written > ASYNC_RESPONSE_MAX)
                goto failed;
            frame.child_input = (const unsigned char *) VARDATA(response);
            frame.child_input_len = written;
            if (!run_pg_turn(&frame, PG_CHILD_ENTER))
            {
                if (frame.probe_key != 0)
                    diag.child_refused++;
                goto failed;
            }
            if (v29_async_child_start(handle, (const unsigned char *) frame.child_digest_hex, 64,
                                      frame.child_generation, OidIsValid(frame.query_role) ? 1 : 0,
                                      frame.child_input + 12, frame.child_input_len - 12) != ASYNC_DONE)
            {
                frame.first_sqlstate = ERRCODE_OBJECT_NOT_IN_PREREQUISITE_STATE;
                goto failed;
            }
            if (frame.probe_key != 0)
                diag.child_pushed++;
            continue;
        }
        frame.result_len = 0;
        if (turn == ASYNC_QUERY)
        {
            frame.query_input = (const unsigned char *) VARDATA(response);
            frame.query_input_len = written;
            if (!run_pg_turn(&frame, PG_QUERY))
                goto failed;
        }
        else if (turn != ASYNC_YIELD)
            goto failed;
        else if (frame.vector_kind == 1 && frame.probe_key != 0 &&
                 frame.probe_mode == PROBE_PAUSE && diag.pause_at_poll == 0)
        {
            if (!run_pg_turn(&frame, PG_PAUSE_ROOT))
                goto failed;
        }
        if (v29_async_complete(handle, ticket, frame.query_result, frame.result_len) != ASYNC_DONE)
            goto failed;
    }
    if (frame.probe_key != 0 && !frame.fuel_sample_pending)
    {
        uint64 fb = 0, fa = 0;
        if (v29_async_fuel_stats(handle, &fb, &fa) == ASYNC_DONE)
        {
            diag.fuel_before_child = fb;
            diag.fuel_after_child = fa;
        }
    }
    drop_failed = v29_async_drop(handle) != ASYNC_DONE;
    handle = NULL;
    if (drop_failed || !run_pg_turn(&frame, PG_FINISH))
        goto failed;
    if (frame.probe_key != 0)
    {
        diag.finished = true;
        diag.succeeded = ((unsigned char *) VARDATA(response))[0] == 0;
    }
    SET_VARSIZE(response, VARHDRSZ + written);
    PG_RETURN_BYTEA_P(response);

failed:
    if (frame.probe_key != 0 && frame.probe_key == diag.key)
    {
        diag.finished = true;
        diag.sqlstate = frame.first_sqlstate ? frame.first_sqlstate : ERRCODE_INTERNAL_ERROR;
        diag.peer_cancel = frame.cancel_label == CANCEL_USER;
    }
    if (handle != NULL)
    {
        drop_failed = v29_async_drop(handle) != ASYNC_DONE;
        dropped_live_runtime = !drop_failed;
    }
    if (frame.probe_copy_fault_entered && frame.first_sqlstate == ERRCODE_QUERY_CANCELED &&
        frame.cleanup_sqlstate == ERRCODE_OUT_OF_MEMORY)
        ereport(FATAL, (errcode(ERRCODE_INTERNAL_ERROR),
                        errmsg("async probe cleanup isolation: first=57014 cleanup=53200 drop=%d",
                               dropped_live_runtime ? 1 : 0)));
    if (drop_failed || frame.cleanup_sqlstate != 0)
        ereport(FATAL, (errcode(ERRCODE_INTERNAL_ERROR), errmsg("async execution cleanup failed")));
    /* A newly pending PG interrupt wins even after a first semantic error. */
    CHECK_FOR_INTERRUPTS();
    if (frame.first_sqlstate == ERRCODE_QUERY_CANCELED)
    {
        if (frame.cancel_label == CANCEL_STATEMENT)
            ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("canceling statement due to statement timeout")));
        if (frame.cancel_label == CANCEL_USER)
            ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("canceling statement due to user request")));
    }
    ereport(ERROR, (errcode(frame.first_sqlstate ? frame.first_sqlstate : ERRCODE_INTERNAL_ERROR),
                    errmsg("async backend execution failed")));
    PG_RETURN_NULL();
}

Datum
_execute_async_step_native_wrapper(PG_FUNCTION_ARGS)
{
    return execute_step_dispatch(fcinfo, false, false);
}

Datum
_execute_async_child_step_native_wrapper(PG_FUNCTION_ARGS)
{
    return execute_step_dispatch(fcinfo, true, false);
}

Datum
_execute_async_vector_probe_wrapper(PG_FUNCTION_ARGS)
{
    return execute_step_dispatch(fcinfo, false, true);
}
