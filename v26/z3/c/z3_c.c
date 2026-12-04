// v26-Z3 pure C + wasmtime-c-api spike candidate. Not production code.
#include "postgres.h"

#include "access/xact.h"
#include "executor/spi.h"
#include "fmgr.h"
#include "miscadmin.h"
#include "utils/builtins.h"
#include "utils/elog.h"
#include "utils/errcodes.h"
#include "utils/resowner.h"
#include "lib/stringinfo.h"

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include <wasmtime.h>
#include <wasmtime/component.h>

#include "component_bytes.h"

PG_MODULE_MAGIC;

#define Z3_ERRCODE ERRCODE_EXTERNAL_ROUTINE_EXCEPTION
#define Z3_FUEL_BUDGET UINT64_C(1000000)
#define Z3_STORE_MEMORY_LIMIT INT64_C(67108864)

typedef enum Z3HostMode
{
    Z3_HOST_NONE = -1,
    Z3_HOST_NORMAL = 0,
    Z3_HOST_UNPROTECTED_LONGJMP = 1,
    Z3_HOST_PROTECTED_ERROR = 2
} Z3HostMode;

typedef struct Z3RunResult
{
    bool success;
    const char *phase;
    char *error_message;
    uint8_t *output;
    size_t output_len;
} Z3RunResult;

static void append_json_string(StringInfo buf, const char *text);
static void run_z3_component(const uint8_t *component_bytes, size_t component_len,
                             const uint8_t *input, size_t input_len,
                             bool conservative_config, Z3HostMode host_mode, Z3RunResult *result);

Datum z3_probe(PG_FUNCTION_ARGS);
Datum z3_probe_conservative(PG_FUNCTION_ARGS);
Datum z3_trap_probe(PG_FUNCTION_ARGS);
Datum z3_trap_probe_conservative(PG_FUNCTION_ARGS);
Datum z3_error_probe(PG_FUNCTION_ARGS);
Datum z3_cancel_probe(PG_FUNCTION_ARGS);
Datum z3_e1_catch_error(PG_FUNCTION_ARGS);
Datum z3_e5_error_value(PG_FUNCTION_ARGS);
Datum z3_e5_cancel_probe(PG_FUNCTION_ARGS);
Datum z3_debug_xact_state(PG_FUNCTION_ARGS);
Datum z3_host_echo_probe(PG_FUNCTION_ARGS);
Datum z3_e3_longjmp(PG_FUNCTION_ARGS);
Datum z3_e3_protected(PG_FUNCTION_ARGS);

PG_FUNCTION_INFO_V1(z3_probe);
PG_FUNCTION_INFO_V1(z3_probe_conservative);
PG_FUNCTION_INFO_V1(z3_trap_probe);
PG_FUNCTION_INFO_V1(z3_trap_probe_conservative);
PG_FUNCTION_INFO_V1(z3_error_probe);
PG_FUNCTION_INFO_V1(z3_cancel_probe);
PG_FUNCTION_INFO_V1(z3_e1_catch_error);
PG_FUNCTION_INFO_V1(z3_e5_error_value);
PG_FUNCTION_INFO_V1(z3_e5_cancel_probe);
PG_FUNCTION_INFO_V1(z3_debug_xact_state);
PG_FUNCTION_INFO_V1(z3_host_echo_probe);
PG_FUNCTION_INFO_V1(z3_e3_longjmp);
PG_FUNCTION_INFO_V1(z3_e3_protected);

static char *
copy_wasmtime_error_and_delete(wasmtime_error_t *error)
{
    wasm_name_t message;
    char *copy;

    wasmtime_error_message(error, &message);
    copy = palloc(message.size + 1);
    memcpy(copy, message.data, message.size);
    copy[message.size] = '\0';
    wasm_name_delete(&message);
    wasmtime_error_delete(error);
    return copy;
}

static bool
make_component_input(const uint8_t *input, size_t input_len, wasmtime_component_val_t *value)
{
    value->kind = WASMTIME_COMPONENT_LIST;
    wasmtime_component_vallist_new_uninit(&value->of.list, input_len);
    if (input_len != 0 && value->of.list.data == NULL)
        return false;
    for (size_t i = 0; i < input_len; i++)
    {
        value->of.list.data[i].kind = WASMTIME_COMPONENT_U8;
        value->of.list.data[i].of.u8 = input[i];
    }
    return true;
}

static bool
extract_component_output(wasmtime_component_val_t *value, Z3RunResult *result)
{
    if (value->kind != WASMTIME_COMPONENT_LIST)
    {
        result->error_message = pstrdup("component result was not a list value");
        return false;
    }
    result->output_len = value->of.list.size;
    result->output = palloc(result->output_len == 0 ? 1 : result->output_len);
    for (size_t i = 0; i < value->of.list.size; i++)
    {
        wasmtime_component_val_t *item = &value->of.list.data[i];
        if (item->kind != WASMTIME_COMPONENT_U8)
        {
            result->error_message = pstrdup("component output list contained a non-u8 element");
            result->output = NULL;
            result->output_len = 0;
            return false;
        }
        result->output[i] = item->of.u8;
    }
    return true;
}

static wasmtime_error_t *
z3_trigger_error_callback(void *env, wasmtime_context_t *context,
                          const wasmtime_component_func_type_t *ty,
                          wasmtime_component_val_t *args, size_t nargs,
                          wasmtime_component_val_t *results, size_t nresults)
{
    Z3HostMode mode = *(Z3HostMode *) env;
    (void) context;
    (void) ty;
    (void) args;
    (void) nargs;
    (void) results;
    (void) nresults;

    if (mode == Z3_HOST_NORMAL)
        return NULL;

    if (mode == Z3_HOST_UNPROTECTED_LONGJMP)
    {
        ereport(ERROR,
                (errcode(Z3_ERRCODE),
                 errmsg("z3 E3 deliberate PostgreSQL longjmp through live wasmtime frames")));
        return NULL;
    }

    /* Protected comparison: keep PostgreSQL longjmp inside this narrow C boundary. */
    {
        MemoryContext oldcontext = CurrentMemoryContext;
        ResourceOwner oldowner = CurrentResourceOwner;
        volatile bool caught = false;
        volatile char *message_copy = NULL;

        BeginInternalSubTransaction(NULL);
        MemoryContextSwitchTo(oldcontext);
        PG_TRY();
        {
            ereport(ERROR,
                    (errcode(Z3_ERRCODE),
                     errmsg("z3 E3 protected host trigger-error")));
            ReleaseCurrentSubTransaction();
            MemoryContextSwitchTo(oldcontext);
            CurrentResourceOwner = oldowner;
        }
        PG_CATCH();
        {
            ErrorData *edata;

            MemoryContextSwitchTo(oldcontext);
            edata = CopyErrorData();
            FlushErrorState();
            RollbackAndReleaseCurrentSubTransaction();
            MemoryContextSwitchTo(oldcontext);
            CurrentResourceOwner = oldowner;

            if (edata->sqlerrcode == ERRCODE_QUERY_CANCELED)
                ReThrowError(edata);
            message_copy = (volatile char *) pstrdup(edata->message == NULL ? "unknown PostgreSQL error" : edata->message);
            caught = true;
        }
        PG_END_TRY();

        if (caught)
            return wasmtime_error_new((const char *) message_copy);
    }
    return NULL;
}

static void
run_z3_component(const uint8_t *component_bytes, size_t component_len,
                 const uint8_t *input, size_t input_len,
                 bool conservative_config, Z3HostMode host_mode, Z3RunResult *result)
{
    wasm_config_t *config = NULL;
    wasm_engine_t *engine = NULL;
    wasmtime_component_t *component = NULL;
    wasmtime_store_t *store = NULL;
    wasmtime_context_t *context = NULL;
    wasmtime_component_linker_t *linker = NULL;
    wasmtime_component_linker_instance_t *root = NULL;
    wasmtime_component_instance_t instance;
    wasmtime_component_export_index_t *export_index = NULL;
    wasmtime_component_func_t func;
    wasmtime_component_val_t input_value;
    wasmtime_component_val_t output_value;
    wasmtime_error_t *error = NULL;
    bool have_input = false;
    bool have_output = false;
    bool root_acquired = false;
    Z3HostMode callback_mode = host_mode;

    memset(result, 0, sizeof(*result));
    result->phase = "not-started";
    memset(&instance, 0, sizeof(instance));
    memset(&func, 0, sizeof(func));
    memset(&input_value, 0, sizeof(input_value));
    memset(&output_value, 0, sizeof(output_value));
    output_value.kind = WASMTIME_COMPONENT_BOOL;

    config = wasm_config_new();
    if (config == NULL)
    {
        result->phase = "config";
        result->error_message = pstrdup("wasm_config_new returned null");
        return;
    }
    wasmtime_config_consume_fuel_set(config, true);
    if (conservative_config)
    {
        wasmtime_config_macos_use_mach_ports_set(config, false);
        wasmtime_config_signals_based_traps_set(config, false);
    }

    engine = wasm_engine_new_with_config(config);
    if (engine == NULL)
    {
        result->phase = "engine";
        result->error_message = pstrdup("wasm_engine_new_with_config returned null");
        goto cleanup;
    }

    error = wasmtime_component_new(engine, component_bytes, component_len, &component);
    if (error != NULL)
    {
        result->phase = "component-compile";
        result->error_message = copy_wasmtime_error_and_delete(error);
        goto cleanup;
    }

    store = wasmtime_store_new(engine, NULL, NULL);
    if (store == NULL)
    {
        result->phase = "store-new";
        result->error_message = pstrdup("wasmtime_store_new returned null");
        goto cleanup;
    }
    context = wasmtime_store_context(store);
    wasmtime_store_limiter(store, Z3_STORE_MEMORY_LIMIT, 1024, 128, 128, 128);
    error = wasmtime_context_set_fuel(context, Z3_FUEL_BUDGET);
    if (error != NULL)
    {
        result->phase = "fuel-set";
        result->error_message = copy_wasmtime_error_and_delete(error);
        goto cleanup;
    }

    linker = wasmtime_component_linker_new(engine);
    if (linker == NULL)
    {
        result->phase = "linker-new";
        result->error_message = pstrdup("wasmtime_component_linker_new returned null");
        goto cleanup;
    }

    if (host_mode != Z3_HOST_NONE)
    {
        root = wasmtime_component_linker_root(linker);
        if (root == NULL)
        {
            result->phase = "linker-root";
            result->error_message = pstrdup("wasmtime_component_linker_root returned null");
            goto cleanup;
        }
        root_acquired = true;
        error = wasmtime_component_linker_instance_add_func(
            root, "trigger-error", strlen("trigger-error"), z3_trigger_error_callback, &callback_mode, NULL);
        if (error != NULL)
        {
            result->phase = "linker-add-host-func";
            result->error_message = copy_wasmtime_error_and_delete(error);
            goto cleanup;
        }
        wasmtime_component_linker_instance_delete(root);
        root = NULL;
        root_acquired = false;
    }

    error = wasmtime_component_linker_instantiate(linker, context, component, &instance);
    if (error != NULL)
    {
        result->phase = "instantiate";
        result->error_message = copy_wasmtime_error_and_delete(error);
        goto cleanup;
    }

    export_index = wasmtime_component_get_export_index(component, NULL, "probe", strlen("probe"));
    if (export_index == NULL)
    {
        result->phase = "export-index";
        result->error_message = pstrdup("probe export index not found");
        goto cleanup;
    }
    if (!wasmtime_component_instance_get_func(&instance, context, export_index, &func))
    {
        result->phase = "export-func";
        result->error_message = pstrdup("probe export was not a function");
        goto cleanup;
    }

    if (!make_component_input(input, input_len, &input_value))
    {
        result->phase = "input-list-construct";
        result->error_message = pstrdup("could not allocate typed list<u8> input value");
        goto cleanup;
    }
    have_input = true;

    error = wasmtime_component_func_call(&func, context, &input_value, 1, &output_value, 1);
    have_output = true;
    if (error != NULL)
    {
        result->phase = "component-call";
        result->error_message = copy_wasmtime_error_and_delete(error);
        goto cleanup;
    }
    if (!extract_component_output(&output_value, result))
    {
        result->phase = "output-list-extract";
        goto cleanup;
    }
    result->success = true;
    result->phase = "ok";

cleanup:
    if (have_output)
        wasmtime_component_val_delete(&output_value);
    if (have_input)
        wasmtime_component_val_delete(&input_value);
    if (export_index != NULL)
        wasmtime_component_export_index_delete(export_index);
    if (root_acquired && root != NULL)
        wasmtime_component_linker_instance_delete(root);
    if (linker != NULL)
        wasmtime_component_linker_delete(linker);
    if (component != NULL)
        wasmtime_component_delete(component);
    if (store != NULL)
        wasmtime_store_delete(store);
    if (engine != NULL)
        wasm_engine_delete(engine);
}

static bytea *
bytea_from_bytes(const uint8_t *bytes, size_t len)
{
    bytea *out = (bytea *) palloc(VARHDRSZ + len);
    SET_VARSIZE(out, VARHDRSZ + len);
    memcpy(VARDATA(out), bytes, len);
    return out;
}

static void
raise_z3_wasm_error(const char *probe, const Z3RunResult *result)
{
    ereport(ERROR,
            (errcode(Z3_ERRCODE),
             errmsg("%s failed at %s", probe, result->phase),
             errdetail("%s", result->error_message == NULL ? "no wasmtime error text captured" : result->error_message)));
}

Datum
z3_probe(PG_FUNCTION_ARGS)
{
    bytea *input = PG_GETARG_BYTEA_P(0);
    Z3RunResult result;
    bytea *out;

    run_z3_component(z3_hello_component_wasm, z3_hello_component_wasm_len,
                     (const uint8_t *) VARDATA_ANY(input), VARSIZE_ANY_EXHDR(input),
                     false, Z3_HOST_NONE, &result);
    if (!result.success)
        raise_z3_wasm_error("z3_probe", &result);
    out = bytea_from_bytes(result.output, result.output_len);
    PG_RETURN_BYTEA_P(out);
}

Datum
z3_probe_conservative(PG_FUNCTION_ARGS)
{
    bytea *input = PG_GETARG_BYTEA_P(0);
    Z3RunResult result;
    bytea *out;

    run_z3_component(z3_hello_component_wasm, z3_hello_component_wasm_len,
                     (const uint8_t *) VARDATA_ANY(input), VARSIZE_ANY_EXHDR(input),
                     true, Z3_HOST_NONE, &result);
    if (!result.success)
        raise_z3_wasm_error("z3_probe_conservative", &result);
    out = bytea_from_bytes(result.output, result.output_len);
    PG_RETURN_BYTEA_P(out);
}

Datum
z3_trap_probe(PG_FUNCTION_ARGS)
{
    bytea *input = PG_GETARG_BYTEA_P(0);
    Z3RunResult result;

    run_z3_component(z3_trap_component_wasm, z3_trap_component_wasm_len,
                     (const uint8_t *) VARDATA_ANY(input), VARSIZE_ANY_EXHDR(input),
                     false, Z3_HOST_NONE, &result);
    if (!result.success)
        raise_z3_wasm_error("z3_trap_probe", &result);

    ereport(ERROR,
            (errcode(ERRCODE_INTERNAL_ERROR),
             errmsg("z3_trap_probe unexpectedly returned a value")));
    PG_RETURN_NULL();
}

Datum
z3_trap_probe_conservative(PG_FUNCTION_ARGS)
{
    bytea *input = PG_GETARG_BYTEA_P(0);
    Z3RunResult result;

    run_z3_component(z3_trap_component_wasm, z3_trap_component_wasm_len,
                     (const uint8_t *) VARDATA_ANY(input), VARSIZE_ANY_EXHDR(input),
                     true, Z3_HOST_NONE, &result);
    if (!result.success)
        raise_z3_wasm_error("z3_trap_probe_conservative", &result);

    ereport(ERROR,
            (errcode(ERRCODE_INTERNAL_ERROR),
             errmsg("z3_trap_probe_conservative unexpectedly returned a value")));
    PG_RETURN_NULL();
}

Datum
z3_error_probe(PG_FUNCTION_ARGS)
{
    (void) fcinfo;
    ereport(ERROR,
            (errcode(Z3_ERRCODE),
             errmsg("z3 deliberate ordinary SQL ERROR for mixed E4 rounds")));
    PG_RETURN_NULL();
}

Datum
z3_cancel_probe(PG_FUNCTION_ARGS)
{
    (void) fcinfo;
    for (int i = 0; i < 500; i++)
    {
        CHECK_FOR_INTERRUPTS();
        pg_usleep(10000L);
    }
    PG_RETURN_TEXT_P(cstring_to_text("z3_cancel_probe_completed_after_bounded_interruptible_loop"));
}

static void
append_json_string(StringInfo buf, const char *text)
{
    const unsigned char *p = (const unsigned char *) (text == NULL ? "" : text);
    appendStringInfoChar(buf, '"');
    for (; *p != '\0'; p++)
    {
        switch (*p)
        {
            case '"':
                appendStringInfoString(buf, "\\\"");
                break;
            case '\\':
                appendStringInfoString(buf, "\\\\");
                break;
            case '\n':
                appendStringInfoString(buf, "\\n");
                break;
            case '\r':
                appendStringInfoString(buf, "\\r");
                break;
            case '\t':
                appendStringInfoString(buf, "\\t");
                break;
            default:
                if (*p < 0x20)
                    appendStringInfo(buf, "\\u%04x", (unsigned int) *p);
                else
                    appendStringInfoChar(buf, (char) *p);
        }
    }
    appendStringInfoChar(buf, '"');
}

static Datum
error_value_text(const char *construction, bool caught, int sqlerrcode, const char *message,
                 int nest_before, int nest_after, int spi_execute_result)
{
    StringInfoData buf;
    initStringInfo(&buf);
    appendStringInfoString(&buf, "{\"construction\":");
    append_json_string(&buf, construction);
    appendStringInfoString(&buf, ",\"caught\":");
    appendStringInfoString(&buf, caught ? "true" : "false");
    appendStringInfoString(&buf, ",\"sqlstate\":");
    if (sqlerrcode != 0)
        append_json_string(&buf, unpack_sql_state(sqlerrcode));
    else
        appendStringInfoString(&buf, "null");
    appendStringInfoString(&buf, ",\"message\":");
    append_json_string(&buf, message == NULL ? "" : message);
    appendStringInfo(&buf,
                     ",\"nest_before\":%d,\"nest_after\":%d,\"is_subtransaction_after\":%s,\"spi_execute_result\":%d}",
                     nest_before, nest_after, IsSubTransaction() ? "true" : "false", spi_execute_result);
    PG_RETURN_TEXT_P(cstring_to_text(buf.data));
}

Datum
z3_e1_catch_error(PG_FUNCTION_ARGS)
{
    MemoryContext oldcontext = CurrentMemoryContext;
    ResourceOwner oldowner = CurrentResourceOwner;
    volatile bool caught = false;
    volatile int sqlerrcode = 0;
    volatile int spi_execute_result = -1;
    volatile char *message_copy = NULL;
    int nest_before = GetCurrentTransactionNestLevel();

    PG_TRY();
    {
        int connect_rc = SPI_connect();
        if (connect_rc != SPI_OK_CONNECT)
            ereport(ERROR,
                    (errcode(ERRCODE_INTERNAL_ERROR),
                     errmsg("z3 E1 SPI_connect failed: %d", connect_rc)));
        spi_execute_result = SPI_execute("select * from z3_missing_table_for_e1", true, 0);
        SPI_finish();
    }
    PG_CATCH();
    {
        ErrorData *edata;

        MemoryContextSwitchTo(oldcontext);
        edata = CopyErrorData();
        FlushErrorState();
        CurrentResourceOwner = oldowner;
        sqlerrcode = edata->sqlerrcode;
        message_copy = (volatile char *) pstrdup(edata->message == NULL ? "" : edata->message);
        caught = true;
    }
    PG_END_TRY();

    return error_value_text("minimal_direct_pg_try_no_internal_subtransaction_spi_not_finished_on_catch",
                            (bool) caught, (int) sqlerrcode, (const char *) message_copy,
                            nest_before, GetCurrentTransactionNestLevel(), (int) spi_execute_result);
}

Datum
z3_e5_error_value(PG_FUNCTION_ARGS)
{
    MemoryContext oldcontext = CurrentMemoryContext;
    ResourceOwner oldowner = CurrentResourceOwner;
    volatile bool caught = false;
    volatile int sqlerrcode = 0;
    volatile int spi_execute_result = -1;
    volatile char *message_copy = NULL;
    int nest_before = GetCurrentTransactionNestLevel();

    BeginInternalSubTransaction(NULL);
    MemoryContextSwitchTo(oldcontext);
    PG_TRY();
    {
        int connect_rc = SPI_connect();
        if (connect_rc != SPI_OK_CONNECT)
            ereport(ERROR,
                    (errcode(ERRCODE_INTERNAL_ERROR),
                     errmsg("z3 E5 SPI_connect failed: %d", connect_rc)));
        spi_execute_result = SPI_execute("select * from z3_missing_table_for_e5", true, 0);
        SPI_finish();

        ReleaseCurrentSubTransaction();
        MemoryContextSwitchTo(oldcontext);
        CurrentResourceOwner = oldowner;
    }
    PG_CATCH();
    {
        ErrorData *edata;

        MemoryContextSwitchTo(oldcontext);
        edata = CopyErrorData();
        FlushErrorState();
        RollbackAndReleaseCurrentSubTransaction();
        MemoryContextSwitchTo(oldcontext);
        CurrentResourceOwner = oldowner;

        if (edata->sqlerrcode == ERRCODE_QUERY_CANCELED)
            ReThrowError(edata);
        sqlerrcode = edata->sqlerrcode;
        message_copy = (volatile char *) pstrdup(edata->message == NULL ? "" : edata->message);
        caught = true;
    }
    PG_END_TRY();

    return error_value_text("canonical_internal_subtransaction_pg_try_copy_flush_rollback_release",
                            (bool) caught, (int) sqlerrcode, (const char *) message_copy,
                            nest_before, GetCurrentTransactionNestLevel(), (int) spi_execute_result);
}

Datum
z3_e5_cancel_probe(PG_FUNCTION_ARGS)
{
    MemoryContext oldcontext = CurrentMemoryContext;
    ResourceOwner oldowner = CurrentResourceOwner;
    volatile bool caught = false;
    volatile int sqlerrcode = 0;
    volatile char *message_copy = NULL;
    int nest_before = GetCurrentTransactionNestLevel();

    BeginInternalSubTransaction(NULL);
    MemoryContextSwitchTo(oldcontext);
    PG_TRY();
    {
        for (int i = 0; i < 500; i++)
        {
            CHECK_FOR_INTERRUPTS();
            pg_usleep(10000L);
        }
        ReleaseCurrentSubTransaction();
        MemoryContextSwitchTo(oldcontext);
        CurrentResourceOwner = oldowner;
    }
    PG_CATCH();
    {
        ErrorData *edata;

        MemoryContextSwitchTo(oldcontext);
        edata = CopyErrorData();
        FlushErrorState();
        RollbackAndReleaseCurrentSubTransaction();
        MemoryContextSwitchTo(oldcontext);
        CurrentResourceOwner = oldowner;

        if (edata->sqlerrcode == ERRCODE_QUERY_CANCELED)
            ReThrowError(edata);
        sqlerrcode = edata->sqlerrcode;
        message_copy = (volatile char *) pstrdup(edata->message == NULL ? "" : edata->message);
        caught = true;
    }
    PG_END_TRY();

    return error_value_text("canonical_cancel_probe_cancel_rethrow_or_value",
                            (bool) caught, (int) sqlerrcode, (const char *) message_copy,
                            nest_before, GetCurrentTransactionNestLevel(), -1);
}

Datum
z3_debug_xact_state(PG_FUNCTION_ARGS)
{
    (void) fcinfo;
    PG_RETURN_TEXT_P(cstring_to_text(psprintf("nest_level=%d is_subtransaction=%s",
                                              GetCurrentTransactionNestLevel(),
                                              IsSubTransaction() ? "true" : "false")));
}

Datum
z3_host_echo_probe(PG_FUNCTION_ARGS)
{
    bytea *input = PG_GETARG_BYTEA_P(0);
    Z3RunResult result;
    bytea *out;

    run_z3_component(z3_host_import_component_wasm, z3_host_import_component_wasm_len,
                     (const uint8_t *) VARDATA_ANY(input), VARSIZE_ANY_EXHDR(input),
                     false, Z3_HOST_NORMAL, &result);
    if (!result.success)
        raise_z3_wasm_error("z3_host_echo_probe", &result);
    out = bytea_from_bytes(result.output, result.output_len);
    PG_RETURN_BYTEA_P(out);
}

Datum
z3_e3_longjmp(PG_FUNCTION_ARGS)
{
    static const uint8_t input[] = {'E', '3'};
    Z3RunResult result;

    (void) fcinfo;
    run_z3_component(z3_host_import_component_wasm, z3_host_import_component_wasm_len,
                     input, sizeof(input), false, Z3_HOST_UNPROTECTED_LONGJMP, &result);
    if (!result.success)
        raise_z3_wasm_error("z3_e3_longjmp", &result);
    PG_RETURN_TEXT_P(cstring_to_text("unexpected-normal-return"));
}

Datum
z3_e3_protected(PG_FUNCTION_ARGS)
{
    static const uint8_t input[] = {'E', '3'};
    Z3RunResult result;

    (void) fcinfo;
    run_z3_component(z3_host_import_component_wasm, z3_host_import_component_wasm_len,
                     input, sizeof(input), false, Z3_HOST_PROTECTED_ERROR, &result);
    if (!result.success)
        raise_z3_wasm_error("z3_e3_protected", &result);
    PG_RETURN_TEXT_P(cstring_to_text("unexpected-normal-return"));
}
