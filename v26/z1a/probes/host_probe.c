// Z1a wasmtime C API host probe (spike evidence only).
// Invokes the component-level typed export twice through wasmtime_component_func_call.
// The guest-visible allocation/pointer facts are reported back in the bytes returned by step.

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <wasm.h>
#include <wasmtime.h>
#include <wasmtime/component.h>

typedef struct {
  bool is_ok;
  uint8_t *bytes;
  size_t bytes_len;
  char error_string[256];
} call_outcome_t;

static uint32_t le32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void format_error(wasmtime_error_t *error, char *buf, size_t cap) {
  wasm_name_t msg;
  wasmtime_error_message(error, &msg);
  snprintf(buf, cap, "%.*s", (int)msg.size, msg.data);
  wasm_name_delete(&msg);
  wasmtime_error_delete(error);
}

static void outcome_dispose(call_outcome_t *outcome) {
  free(outcome->bytes);
  outcome->bytes = NULL;
  outcome->bytes_len = 0;
}

static int invoke_step(wasm_engine_t *engine,
                       wasmtime_component_linker_t *linker,
                       wasmtime_component_t *component,
                       const uint8_t *input,
                       size_t input_len,
                       call_outcome_t *outcome,
                       char *errbuf,
                       size_t errcap) {
  memset(outcome, 0, sizeof(*outcome));
  wasmtime_store_t *store = wasmtime_store_new(engine, NULL, NULL);
  if (!store) {
    snprintf(errbuf, errcap, "wasmtime_store_new failed");
    return 1;
  }
  wasmtime_context_t *ctx = wasmtime_store_context(store);
  wasmtime_component_instance_t instance;
  wasmtime_error_t *error = wasmtime_component_linker_instantiate(linker, ctx, component, &instance);
  if (error) {
    format_error(error, errbuf, errcap);
    wasmtime_store_delete(store);
    return 1;
  }
  wasmtime_component_export_index_t *index =
      wasmtime_component_instance_get_export_index(&instance, ctx, NULL, "step", 4);
  if (!index) {
    snprintf(errbuf, errcap, "missing component export: step");
    wasmtime_store_delete(store);
    return 1;
  }
  wasmtime_component_func_t step;
  if (!wasmtime_component_instance_get_func(&instance, ctx, index, &step)) {
    snprintf(errbuf, errcap, "component export step is not a function");
    wasmtime_store_delete(store);
    return 1;
  }

  wasmtime_component_val_t arg;
  memset(&arg, 0, sizeof(arg));
  arg.kind = WASMTIME_COMPONENT_LIST;
  if (input_len == 0) {
    wasmtime_component_vallist_new_empty(&arg.of.list);
  } else {
    wasmtime_component_vallist_new_uninit(&arg.of.list, input_len);
  }
  for (size_t i = 0; i < input_len; i++) {
    arg.of.list.data[i].kind = WASMTIME_COMPONENT_U8;
    arg.of.list.data[i].of.u8 = input[i];
  }

  wasmtime_component_val_t result;
  memset(&result, 0, sizeof(result));
  result.kind = WASMTIME_COMPONENT_BOOL;
  error = wasmtime_component_func_call(&step, ctx, &arg, 1, &result, 1);
  if (error) {
    format_error(error, errbuf, errcap);
    wasmtime_component_val_delete(&arg);
    wasmtime_store_delete(store);
    return 1;
  }

  int rc = 0;
  if (result.kind != WASMTIME_COMPONENT_RESULT) {
    snprintf(errbuf, errcap, "unexpected top-level component value kind: %u", (unsigned)result.kind);
    rc = 1;
    goto done;
  }
  outcome->is_ok = result.of.result.is_ok;
  wasmtime_component_val_t *payload = result.of.result.val;
  if (outcome->is_ok) {
    if (!payload || payload->kind != WASMTIME_COMPONENT_LIST) {
      snprintf(errbuf, errcap, "ok payload is not a list");
      rc = 1;
      goto done;
    }
    outcome->bytes_len = payload->of.list.size;
    outcome->bytes = malloc(outcome->bytes_len == 0 ? 1 : outcome->bytes_len);
    if (!outcome->bytes) {
      snprintf(errbuf, errcap, "out of memory copying ok payload");
      rc = 1;
      goto done;
    }
    for (size_t i = 0; i < outcome->bytes_len; i++) {
      if (payload->of.list.data[i].kind != WASMTIME_COMPONENT_U8) {
        snprintf(errbuf, errcap, "ok payload element %zu is not u8", i);
        outcome_dispose(outcome);
        rc = 1;
        goto done;
      }
      outcome->bytes[i] = payload->of.list.data[i].of.u8;
    }
  } else {
    if (!payload || payload->kind != WASMTIME_COMPONENT_STRING) {
      snprintf(errbuf, errcap, "err payload is not a string");
      rc = 1;
      goto done;
    }
    size_t n = payload->of.string.size;
    if (n >= sizeof(outcome->error_string)) n = sizeof(outcome->error_string) - 1;
    memcpy(outcome->error_string, payload->of.string.data, n);
    outcome->error_string[n] = '\0';
  }

done:
  wasmtime_component_val_delete(&arg);
  wasmtime_component_val_delete(&result);
  wasmtime_store_delete(store);
  return rc;
}

static void print_hex(FILE *out, const uint8_t *bytes, size_t len) {
  for (size_t i = 0; i < len; i++) fprintf(out, "%02x", bytes[i]);
}

int main(int argc, char **argv) {
  if (argc != 3) {
    fprintf(stderr, "usage: host_probe COMPONENT OUTPUT_JSON\n");
    return 2;
  }

  FILE *f = fopen(argv[1], "rb");
  if (!f) {
    perror("open component");
    return 2;
  }
  if (fseek(f, 0, SEEK_END) != 0) {
    perror("seek component");
    fclose(f);
    return 2;
  }
  long component_len_long = ftell(f);
  if (component_len_long < 0 || fseek(f, 0, SEEK_SET) != 0) {
    perror("measure component");
    fclose(f);
    return 2;
  }
  size_t component_len = (size_t)component_len_long;
  uint8_t *component_bytes = malloc(component_len);
  if (!component_bytes) {
    fclose(f);
    return 2;
  }
  if (fread(component_bytes, 1, component_len, f) != component_len) {
    perror("read component");
    free(component_bytes);
    fclose(f);
    return 2;
  }
  fclose(f);

  wasm_engine_t *engine = wasm_engine_new();
  if (!engine) {
    fprintf(stderr, "wasm_engine_new failed\n");
    free(component_bytes);
    return 1;
  }
  wasmtime_component_t *component = NULL;
  char error[1024] = {0};
  wasmtime_error_t *compile_error = wasmtime_component_new(engine, component_bytes, component_len, &component);
  if (compile_error) {
    format_error(compile_error, error, sizeof(error));
    fprintf(stderr, "component_new: %s\n", error);
    wasm_engine_delete(engine);
    free(component_bytes);
    return 1;
  }
  wasmtime_component_linker_t *linker = wasmtime_component_linker_new(engine);
  if (!linker) {
    fprintf(stderr, "wasmtime_component_linker_new failed\n");
    wasmtime_component_delete(component);
    wasm_engine_delete(engine);
    free(component_bytes);
    return 1;
  }

  static const uint8_t ok_input[] = {'A', 'B', 'C', 0, 255};
  call_outcome_t ok_case;
  call_outcome_t empty_case;
  if (invoke_step(engine, linker, component, ok_input, sizeof(ok_input), &ok_case, error, sizeof(error)) != 0) {
    fprintf(stderr, "ok-case invoke: %s\n", error);
    return 1;
  }
  if (invoke_step(engine, linker, component, NULL, 0, &empty_case, error, sizeof(error)) != 0) {
    fprintf(stderr, "empty-case invoke: %s\n", error);
    outcome_dispose(&ok_case);
    return 1;
  }
  if (!ok_case.is_ok || ok_case.bytes_len < 32) {
    fprintf(stderr, "ok-case did not return the expected binary report\n");
    outcome_dispose(&ok_case);
    outcome_dispose(&empty_case);
    return 1;
  }

  FILE *json = fopen(argv[2], "w");
  if (!json) {
    perror("open output json");
    outcome_dispose(&ok_case);
    outcome_dispose(&empty_case);
    return 2;
  }
  fprintf(json, "{\n");
  fprintf(json, "  \"host_api\": \"wasmtime-c-api component\",\n");
  fprintf(json, "  \"component\": \"%s\",\n", argv[1]);
  fprintf(json, "  \"ok_case\": {\n");
  fprintf(json, "    \"input_hex\": \"");
  print_hex(json, ok_input, sizeof(ok_input));
  fprintf(json, "\",\n");
  fprintf(json, "    \"result_is_ok\": true,\n");
  fprintf(json, "    \"payload_len\": %zu,\n", ok_case.bytes_len);
  fprintf(json, "    \"magic_hex\": \"");
  print_hex(json, ok_case.bytes, 4);
  fprintf(json, "\",\n");
  fprintf(json, "    \"in_ptr\": %u,\n", le32(ok_case.bytes + 4));
  fprintf(json, "    \"in_len\": %u,\n", le32(ok_case.bytes + 8));
  fprintf(json, "    \"realloc_count\": %u,\n", le32(ok_case.bytes + 12));
  fprintf(json, "    \"realloc_align\": %u,\n", le32(ok_case.bytes + 16));
  fprintf(json, "    \"realloc_new_len\": %u,\n", le32(ok_case.bytes + 20));
  fprintf(json, "    \"realloc_ptr\": %u,\n", le32(ok_case.bytes + 24));
  fprintf(json, "    \"ret_ptr\": %u,\n", le32(ok_case.bytes + 28));
  fprintf(json, "    \"echo_hex\": \"");
  print_hex(json, ok_case.bytes + 32, ok_case.bytes_len - 32);
  fprintf(json, "\"\n");
  fprintf(json, "  },\n");
  fprintf(json, "  \"empty_case\": {\n");
  fprintf(json, "    \"result_is_ok\": %s,\n", empty_case.is_ok ? "true" : "false");
  fprintf(json, "    \"error_string\": \"%s\"\n", empty_case.error_string);
  fprintf(json, "  }\n");
  fprintf(json, "}\n");
  if (fclose(json) != 0) {
    perror("close output json");
    outcome_dispose(&ok_case);
    outcome_dispose(&empty_case);
    return 2;
  }

  outcome_dispose(&ok_case);
  outcome_dispose(&empty_case);
  wasmtime_component_linker_delete(linker);
  wasmtime_component_delete(component);
  wasm_engine_delete(engine);
  free(component_bytes);
  return 0;
}
