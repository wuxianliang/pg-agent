/* v26 W6 spike fixture body: independent C17 implementation. */
#include <wasm_simd128.h>

typedef unsigned char u8;
typedef unsigned int u32;

static void *c17_marker_storage(void) {
  static u8 marker[4] = {'C', '1', '7', 0};
  return marker;
}

static void c17_store_le32(u8 *dst, u32 value) {
  dst[0] = (u8)(value & 0xffu);
  dst[1] = (u8)((value >> 8) & 0xffu);
  dst[2] = (u8)((value >> 16) & 0xffu);
  dst[3] = (u8)((value >> 24) & 0xffu);
}

__attribute__((target("simd128")))
u32 w6_c17_body_run(const u8 *input, u32 input_len, u8 *output) {
  u32 newline_count = 0;
  u32 maximum = 0;
  u32 current = 0;
  u32 i = 0;
  u8 *marker = c17_marker_storage();
  const v128_t one = wasm_i8x16_splat(1);

  if (input_len == 0) {
    return 0;
  }

  for (i = 0; i < 4; i++) {
    output[i] = marker[i];
  }

  for (i = 0; i + 16 <= input_len; i += 16) {
    const v128_t bytes = wasm_v128_load(input + i);
    const v128_t newline_bits = wasm_i8x16_eq(bytes, wasm_i8x16_splat(0x0a));
    u32 mask = wasm_i8x16_bitmask(newline_bits);
    wasm_v128_store(output + 16 + i, wasm_i8x16_add(bytes, one));
    newline_count += (u32)__builtin_popcount(mask);
    if (mask == 0) {
      current += 16;
    } else {
      u32 previous = 0xffffffffu;
      while (mask != 0) {
        const u32 position = (u32)__builtin_ctz(mask);
        current += position - previous - 1u;
        if (current > maximum) {
          maximum = current;
        }
        current = 0;
        previous = position;
        mask &= mask - 1u;
      }
      current = 15u - previous;
    }
  }

  for (; i < input_len; i++) {
    const u8 byte = input[i];
    output[16 + i] = (u8)(byte + 1u);
    if (byte == 0x0au) {
      newline_count++;
      if (current > maximum) {
        maximum = current;
      }
      current = 0;
    } else {
      current++;
    }
  }

  if (input[input_len - 1] != 0x0au) {
    newline_count++;
    if (current > maximum) {
      maximum = current;
    }
  }

  c17_store_le32(output + 4, newline_count);
  c17_store_le32(output + 8, input_len - (newline_count - (input[input_len - 1] != 0x0au ? 1u : 0u)));
  c17_store_le32(output + 12, maximum);
  return 16 + input_len;
}
