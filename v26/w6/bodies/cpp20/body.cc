// v26 W6 spike fixture body: independent C++20 implementation.
#include <wasm_simd128.h>

typedef unsigned char u8;
typedef unsigned int u32;

namespace w6cpp_body {

enum class MarkerByte : u8 { first = 'C', second = 'P', third = 'P', nul = 0 };

consteval u32 output_prefix_bytes() {
  return 16u;
}

constexpr u8 marker_value(MarkerByte byte) {
  return static_cast<u8>(byte);
}

constexpr u8 advance_byte(u8 value) {
  return static_cast<u8>((static_cast<u32>(value) + 1u) & 0xffu);
}

struct SegmentStats {
  u32 lines;
  u32 total;
  u32 maximum;
};

static void write_le32(u8 *dst, u32 value) {
  dst[0] = static_cast<u8>(value & 0xffu);
  dst[1] = static_cast<u8>((value >> 8) & 0xffu);
  dst[2] = static_cast<u8>((value >> 16) & 0xffu);
  dst[3] = static_cast<u8>((value >> 24) & 0xffu);
}

__attribute__((target("simd128")))
u32 run(const u8 *input, u32 input_len, u8 *output) {
  constexpr u32 prefix = output_prefix_bytes();
  constexpr MarkerByte marker[4] = {MarkerByte::first, MarkerByte::second, MarkerByte::third, MarkerByte::nul};
  SegmentStats stats{0, 0, 0};
  u32 newline_count = 0;
  u32 current_segment = 0;
  u32 i = 0;
  const v128_t increment = wasm_i8x16_splat(1);
  const v128_t newline = wasm_i8x16_splat(0x0a);

  if (input_len == 0) {
    return 0;
  }

  for (i = 0; i < 4; i++) {
    output[i] = marker_value(marker[i]);
  }

  for (i = 0; i + 16 <= input_len; i += 16) {
    const v128_t bytes = wasm_v128_load(input + i);
    u32 mask = wasm_i8x16_bitmask(wasm_i8x16_eq(bytes, newline));
    wasm_v128_store(output + prefix + i, wasm_i8x16_add(bytes, increment));
    newline_count += static_cast<u32>(__builtin_popcount(mask));
    if (mask == 0) {
      current_segment += 16;
    } else {
      u32 previous_newline = 0xffffffffu;
      while (mask != 0) {
        const u32 position = static_cast<u32>(__builtin_ctz(mask));
        current_segment += position - previous_newline - 1u;
        if (current_segment > stats.maximum) {
          stats.maximum = current_segment;
        }
        current_segment = 0;
        previous_newline = position;
        mask &= mask - 1u;
      }
      current_segment = 15u - previous_newline;
    }
  }

  for (; i < input_len; i++) {
    const u8 byte = input[i];
    output[prefix + i] = advance_byte(byte);
    if (byte == static_cast<u8>(0x0a)) {
      newline_count++;
      if (current_segment > stats.maximum) {
        stats.maximum = current_segment;
      }
      current_segment = 0;
    } else {
      current_segment++;
    }
  }

  const bool trailing_segment = input[input_len - 1] != static_cast<u8>(0x0a);
  if (trailing_segment) {
    if (current_segment > stats.maximum) {
      stats.maximum = current_segment;
    }
  }
  stats.lines = newline_count + (trailing_segment ? 1u : 0u);
  stats.total = input_len - newline_count;

  write_le32(output + 4, stats.lines);
  write_le32(output + 8, stats.total);
  write_le32(output + 12, stats.maximum);
  return prefix + input_len;
}

} // namespace w6cpp_body
