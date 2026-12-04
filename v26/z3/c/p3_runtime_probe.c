// Standalone wasmtime-c-api 51 evidence probe for the Z3 pure-C candidate.
// It is not a PostgreSQL extension and does not use PostgreSQL APIs.
#include <errno.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <wasmtime.h>
#include <wasmtime/component.h>

#include "component_bytes.h"

typedef struct
{
    bool conservative;
    bool fuel_enabled;
    bool set_fuel_before_call;
    uint64_t fuel_before_call;
    bool limiter_enabled;
    int64_t limiter_memory_size;
    bool epoch_enabled;
    bool epoch_callback_enabled;
    uint64_t epoch_increments_before_call;
    int host_mode; /* -1 no host import, 0 normal return, 1 wasmtime error return */
    const uint8_t *component;
    size_t component_len;
    const uint8_t *input;
    size_t input_len;
} Scenario;

typedef struct
{
    bool ok;
    char *error;
    const char *phase;
    uint8_t *output;
    size_t output_len;
    bool fuel_remaining_valid;
    uint64_t fuel_remaining;
    int epoch_callback_count;
    double call_ns;
} ScenarioResult;

typedef struct
{
    int count;
} EpochCallbackState;

static char *
copy_error_and_delete(wasmtime_error_t *error)
{
    wasm_name_t message;
    char *copy;

    wasmtime_error_message(error, &message);
    copy = malloc(message.size + 1);
    if (copy == NULL)
    {
        wasm_name_delete(&message);
        wasmtime_error_delete(error);
        return strdup("<out of memory copying wasmtime error>");
    }
    memcpy(copy, message.data, message.size);
    copy[message.size] = '\0';
    wasm_name_delete(&message);
    wasmtime_error_delete(error);
    return copy;
}

static wasmtime_error_t *
epoch_stop_callback(const wasmtime_context_t *context, void *data,
                    uint64_t *epoch_deadline_delta,
                    wasmtime_update_deadline_kind_t *update_kind)
{
    EpochCallbackState *state = (EpochCallbackState *) data;
    (void) context;
    state->count++;
    *epoch_deadline_delta = 0;
    *update_kind = WASMTIME_UPDATE_DEADLINE_CONTINUE;
    return wasmtime_error_new("z3 epoch deadline callback stop");
}

static wasmtime_error_t *
host_trigger_callback(void *env, wasmtime_context_t *context,
                      const wasmtime_component_func_type_t *ty,
                      wasmtime_component_val_t *args, size_t nargs,
                      wasmtime_component_val_t *results, size_t nresults)
{
    int mode = *(int *) env;
    (void) context;
    (void) ty;
    (void) args;
    (void) nargs;
    (void) results;
    (void) nresults;
    if (mode == 0)
        return NULL;
    return wasmtime_error_new("z3 host trigger-error synthetic host error");
}

static void
scenario_init(ScenarioResult *result)
{
    memset(result, 0, sizeof(*result));
    result->phase = "not-started";
}

static void
scenario_destroy(ScenarioResult *result)
{
    free(result->error);
    free(result->output);
    result->error = NULL;
    result->output = NULL;
}

static bool
make_input_value(const uint8_t *input, size_t input_len, wasmtime_component_val_t *value, char **error_out)
{
    value->kind = WASMTIME_COMPONENT_LIST;
    wasmtime_component_vallist_new_uninit(&value->of.list, input_len);
    if (input_len != 0 && value->of.list.data == NULL)
    {
        *error_out = strdup("wasmtime_component_vallist_new_uninit returned null data");
        return false;
    }
    for (size_t i = 0; i < input_len; i++)
    {
        value->of.list.data[i].kind = WASMTIME_COMPONENT_U8;
        value->of.list.data[i].of.u8 = input[i];
    }
    return true;
}

static bool
extract_output_list(wasmtime_component_val_t *value, ScenarioResult *result)
{
    if (value->kind != WASMTIME_COMPONENT_LIST)
    {
        result->error = strdup("component result was not a component list value");
        return false;
    }
    result->output_len = value->of.list.size;
    result->output = malloc(result->output_len == 0 ? 1 : result->output_len);
    if (result->output == NULL)
    {
        result->error = strdup("out of memory copying component output");
        return false;
    }
    for (size_t i = 0; i < value->of.list.size; i++)
    {
        wasmtime_component_val_t *item = &value->of.list.data[i];
        if (item->kind != WASMTIME_COMPONENT_U8)
        {
            free(result->output);
            result->output = NULL;
            result->output_len = 0;
            result->error = strdup("component output list contained a non-u8 element");
            return false;
        }
        result->output[i] = item->of.u8;
    }
    return true;
}

static uint64_t
monotonic_ns(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t) ts.tv_sec * UINT64_C(1000000000) + (uint64_t) ts.tv_nsec;
}

static void
run_component_scenario(const Scenario *scenario, ScenarioResult *result)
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
    bool have_instance = false;
    bool root_acquired = false;
    int host_mode = scenario->host_mode;
    EpochCallbackState epoch_state = {0};

    scenario_init(result);
    memset(&instance, 0, sizeof(instance));
    memset(&func, 0, sizeof(func));
    memset(&input_value, 0, sizeof(input_value));
    memset(&output_value, 0, sizeof(output_value));
    output_value.kind = WASMTIME_COMPONENT_BOOL;

    config = wasm_config_new();
    if (config == NULL)
    {
        result->phase = "config";
        result->error = strdup("wasm_config_new returned null");
        return;
    }
    if (scenario->conservative)
    {
        wasmtime_config_macos_use_mach_ports_set(config, false);
        wasmtime_config_signals_based_traps_set(config, false);
    }
    if (scenario->fuel_enabled)
        wasmtime_config_consume_fuel_set(config, true);
    if (scenario->epoch_enabled)
        wasmtime_config_epoch_interruption_set(config, true);

    engine = wasm_engine_new_with_config(config);
    if (engine == NULL)
    {
        result->phase = "engine";
        result->error = strdup("wasm_engine_new_with_config returned null");
        goto cleanup;
    }

    error = wasmtime_component_new(engine, scenario->component, scenario->component_len, &component);
    if (error != NULL)
    {
        result->phase = "component-compile";
        result->error = copy_error_and_delete(error);
        goto cleanup;
    }

    store = wasmtime_store_new(engine, NULL, NULL);
    if (store == NULL)
    {
        result->phase = "store-new";
        result->error = strdup("wasmtime_store_new returned null");
        goto cleanup;
    }
    context = wasmtime_store_context(store);

    if (scenario->limiter_enabled)
        wasmtime_store_limiter(store, scenario->limiter_memory_size, -1, -1, -1, -1);
    if (scenario->fuel_enabled)
    {
        error = wasmtime_context_set_fuel(context, UINT64_C(1000000));
        if (error != NULL)
        {
            result->phase = "fuel-initial-set";
            result->error = copy_error_and_delete(error);
            goto cleanup;
        }
    }
    if (scenario->epoch_enabled)
    {
        wasmtime_context_set_epoch_deadline(context, UINT64_C(1000));
        if (scenario->epoch_callback_enabled)
            wasmtime_store_epoch_deadline_callback(store, epoch_stop_callback, &epoch_state, NULL);
    }

    linker = wasmtime_component_linker_new(engine);
    if (linker == NULL)
    {
        result->phase = "linker-new";
        result->error = strdup("wasmtime_component_linker_new returned null");
        goto cleanup;
    }
    if (scenario->host_mode >= 0)
    {
        root = wasmtime_component_linker_root(linker);
        if (root == NULL)
        {
            result->phase = "linker-root";
            result->error = strdup("wasmtime_component_linker_root returned null");
            goto cleanup;
        }
        root_acquired = true;
        error = wasmtime_component_linker_instance_add_func(
            root, "trigger-error", strlen("trigger-error"), host_trigger_callback, &host_mode, NULL);
        if (error != NULL)
        {
            result->phase = "linker-add-host-func";
            result->error = copy_error_and_delete(error);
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
        result->error = copy_error_and_delete(error);
        goto cleanup;
    }
    have_instance = true;

    export_index = wasmtime_component_get_export_index(component, NULL, "probe", strlen("probe"));
    if (export_index == NULL)
    {
        result->phase = "export-index";
        result->error = strdup("probe export index not found");
        goto cleanup;
    }
    if (!wasmtime_component_instance_get_func(&instance, context, export_index, &func))
    {
        result->phase = "export-func";
        result->error = strdup("probe export was not a function");
        goto cleanup;
    }

    if (scenario->set_fuel_before_call)
    {
        error = wasmtime_context_set_fuel(context, scenario->fuel_before_call);
        if (error != NULL)
        {
            result->phase = "fuel-before-call";
            result->error = copy_error_and_delete(error);
            goto cleanup;
        }
    }
    for (uint64_t i = 0; i < scenario->epoch_increments_before_call; i++)
        wasmtime_engine_increment_epoch(engine);

    if (!make_input_value(scenario->input, scenario->input_len, &input_value, &result->error))
    {
        result->phase = "input-list-construct";
        goto cleanup;
    }
    have_input = true;

    {
        uint64_t started = monotonic_ns();
        error = wasmtime_component_func_call(&func, context, &input_value, 1, &output_value, 1);
        result->call_ns = (double) (monotonic_ns() - started);
    }
    have_output = true;
    if (scenario->fuel_enabled)
    {
        uint64_t remaining = 0;
        wasmtime_error_t *fuel_error = wasmtime_context_get_fuel(context, &remaining);
        if (fuel_error == NULL)
        {
            result->fuel_remaining_valid = true;
            result->fuel_remaining = remaining;
        }
        else
        {
            wasmtime_error_delete(fuel_error);
        }
    }
    if (error != NULL)
    {
        result->phase = "component-call";
        result->error = copy_error_and_delete(error);
        goto cleanup;
    }
    if (!extract_output_list(&output_value, result))
    {
        result->phase = "output-list-extract";
        goto cleanup;
    }
    result->ok = true;
    result->phase = "ok";

cleanup:
    result->epoch_callback_count = epoch_state.count;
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
    if (have_instance)
    {
        /* Component instances are store-owned in the C API; deleting the store releases them. */
    }
    if (component != NULL)
        wasmtime_component_delete(component);
    if (store != NULL)
        wasmtime_store_delete(store);
    if (engine != NULL)
        wasm_engine_delete(engine);
}

static void
print_json_string(const char *text)
{
    const unsigned char *p = (const unsigned char *) (text == NULL ? "" : text);
    putchar('"');
    for (; *p != '\0'; p++)
    {
        switch (*p)
        {
            case '"': fputs("\\\"", stdout); break;
            case '\\': fputs("\\\\", stdout); break;
            case '\n': fputs("\\n", stdout); break;
            case '\r': fputs("\\r", stdout); break;
            case '\t': fputs("\\t", stdout); break;
            default:
                if (*p < 0x20)
                    printf("\\u%04x", (unsigned int) *p);
                else
                    putchar((int) *p);
        }
    }
    putchar('"');
}

static void
print_hex(const uint8_t *bytes, size_t len)
{
    static const char digits[] = "0123456789abcdef";
    putchar('"');
    for (size_t i = 0; i < len; i++)
    {
        putchar(digits[bytes[i] >> 4]);
        putchar(digits[bytes[i] & 0x0f]);
    }
    putchar('"');
}

static void
print_scenario(const char *name, const Scenario *scenario, const ScenarioResult *result)
{
    printf("{\"name\":");
    print_json_string(name);
    printf(",\"ok\":%s,\"phase\":", result->ok ? "true" : "false");
    print_json_string(result->phase);
    printf(",\"error\":");
    print_json_string(result->error == NULL ? "" : result->error);
    printf(",\"output_hex\":");
    print_hex(result->output, result->output_len);
    printf(",\"output_len\":%zu", result->output_len);
    printf(",\"call_ns\":%.0f", result->call_ns);
    printf(",\"fuel_remaining_valid\":%s", result->fuel_remaining_valid ? "true" : "false");
    printf(",\"fuel_remaining\":%" PRIu64, result->fuel_remaining);
    printf(",\"epoch_callback_count\":%d", result->epoch_callback_count);
    printf(",\"config\":{\"conservative\":%s,\"fuel_enabled\":%s,\"epoch_enabled\":%s,\"limiter_enabled\":%s,\"host_mode\":%d,\"epoch_increments_before_call\":%" PRIu64 "}",
           scenario->conservative ? "true" : "false",
           scenario->fuel_enabled ? "true" : "false",
           scenario->epoch_enabled ? "true" : "false",
           scenario->limiter_enabled ? "true" : "false",
           scenario->host_mode,
           scenario->epoch_increments_before_call);
    printf("}");
}

static double
measure_list_value_cost(size_t len, size_t repeats, double *ns_per_value)
{
    uint64_t started = monotonic_ns();
    uint64_t end;
    volatile uint32_t checksum = 0;
    for (size_t rep = 0; rep < repeats; rep++)
    {
        wasmtime_component_val_t value;
        value.kind = WASMTIME_COMPONENT_LIST;
        wasmtime_component_vallist_new_uninit(&value.of.list, len);
        for (size_t i = 0; i < len; i++)
        {
            value.of.list.data[i].kind = WASMTIME_COMPONENT_U8;
            value.of.list.data[i].of.u8 = (uint8_t) (i & 0xff);
        }
        checksum += len == 0 ? 0 : value.of.list.data[len - 1].of.u8;
        wasmtime_component_val_delete(&value);
    }
    end = monotonic_ns();
    *ns_per_value = len == 0 ? 0.0 : (double) (end - started) / ((double) repeats * (double) len);
    (void) checksum;
    return (double) (end - started) / (double) repeats;
}

int
main(void)
{
    static const uint8_t mixed_input[] = {0x41, 0x42, 0x43, 0x00, 0xff};
    Scenario base = {
        .conservative = false,
        .fuel_enabled = false,
        .set_fuel_before_call = false,
        .fuel_before_call = 0,
        .limiter_enabled = false,
        .limiter_memory_size = -1,
        .epoch_enabled = false,
        .epoch_callback_enabled = false,
        .epoch_increments_before_call = 0,
        .host_mode = -1,
        .component = z3_hello_component_wasm,
        .component_len = z3_hello_component_wasm_len,
        .input = mixed_input,
        .input_len = sizeof(mixed_input),
    };
    ScenarioResult result;
    bool first = true;

    printf("{\"schema\":\"v26-z3-c-p3-runtime-v1\",\"artifact_sha256\":{\"hello\":");
    print_json_string(Z3_HELLO_COMPONENT_WASM_SHA256);
    printf(",\"trap\":");
    print_json_string(Z3_TRAP_COMPONENT_WASM_SHA256);
    printf(",\"host_import\":");
    print_json_string(Z3_HOST_IMPORT_COMPONENT_WASM_SHA256);
    printf("},\"scenarios\":[");

#define RUN_SCENARIO(name, modify) \
    do { \
        Scenario scenario = base; \
        modify; \
        run_component_scenario(&scenario, &result); \
        if (!first) putchar(','); \
        first = false; \
        print_scenario(name, &scenario, &result); \
        scenario_destroy(&result); \
    } while (0)

    RUN_SCENARIO("component_default_config", );
    RUN_SCENARIO("component_conservative_mach_ports_false_signals_false", scenario.conservative = true);
    RUN_SCENARIO("fuel_high_success", scenario.fuel_enabled = true; scenario.set_fuel_before_call = true; scenario.fuel_before_call = 100000);
    RUN_SCENARIO("fuel_low_call_error", scenario.fuel_enabled = true; scenario.set_fuel_before_call = true; scenario.fuel_before_call = 1);
    RUN_SCENARIO("fixed_store_limiter_memory_1024", scenario.limiter_enabled = true; scenario.limiter_memory_size = 1024);
    RUN_SCENARIO("epoch_increment_due_error", scenario.epoch_enabled = true; scenario.epoch_increments_before_call = 1001);
    RUN_SCENARIO("epoch_callback_error", scenario.epoch_enabled = true; scenario.epoch_callback_enabled = true; scenario.epoch_increments_before_call = 1001);
    RUN_SCENARIO("trap_component_error_text", scenario.component = z3_trap_component_wasm; scenario.component_len = z3_trap_component_wasm_len);
    RUN_SCENARIO("host_import_normal_return", scenario.component = z3_host_import_component_wasm; scenario.component_len = z3_host_import_component_wasm_len; scenario.host_mode = 0);
    RUN_SCENARIO("host_import_wasmtime_error_return", scenario.component = z3_host_import_component_wasm; scenario.component_len = z3_host_import_component_wasm_len; scenario.host_mode = 1);
#undef RUN_SCENARIO

    printf("],\"list_value_cost\":[");
    const size_t sizes[] = {0, 5, 1024, 65536};
    for (size_t i = 0; i < sizeof(sizes) / sizeof(sizes[0]); i++)
    {
        size_t len = sizes[i];
        size_t repeats = len == 0 ? 2000 : (len <= 1024 ? 500 : 30);
        double ns_per_value = 0.0;
        double ns_per_repeat = measure_list_value_cost(len, repeats, &ns_per_value);
        if (i != 0)
            putchar(',');
        printf("{\"len\":%zu,\"repeats\":%zu,\"construct_fill_delete_ns_per_repeat\":%.0f,\"ns_per_value\":%.3f}",
               len, repeats, ns_per_repeat, ns_per_value);
    }
    printf("]}\n");
    return 0;
}
