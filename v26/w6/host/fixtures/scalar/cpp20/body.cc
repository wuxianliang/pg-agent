// Host-owned scalar reference body for SIMD differential evidence.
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

static void write_le32(u8 *dst, u32 value) {
  dst[0] = static_cast<u8>(value & 0xffu);
  dst[1] = static_cast<u8>((value >> 8) & 0xffu);
  dst[2] = static_cast<u8>((value >> 16) & 0xffu);
  dst[3] = static_cast<u8>((value >> 24) & 0xffu);
}

u32 run(const u8 *input, u32 input_len, u8 *output) {
  constexpr u32 prefix = output_prefix_bytes();
  constexpr MarkerByte marker[4] = {MarkerByte::first, MarkerByte::second, MarkerByte::third, MarkerByte::nul};
  u32 newline_count = 0;
  u32 maximum = 0;
  u32 current = 0;

  if (input_len == 0) {
    return 0;
  }

  for (u32 i = 0; i < 4; i++) {
    output[i] = marker_value(marker[i]);
  }

  for (u32 i = 0; i < input_len; i++) {
    const u8 byte = input[i];
    output[prefix + i] = advance_byte(byte);
    if (byte == static_cast<u8>(0x0a)) {
      newline_count++;
      if (current > maximum) {
        maximum = current;
      }
      current = 0;
    } else {
      current++;
    }
  }

  const bool trailing_segment = input[input_len - 1] != static_cast<u8>(0x0a);
  if (trailing_segment) {
    if (current > maximum) {
      maximum = current;
    }
  }

  write_le32(output + 4, newline_count + (trailing_segment ? 1u : 0u));
  write_le32(output + 8, input_len - newline_count);
  write_le32(output + 12, maximum);
  return prefix + input_len;
}

} // namespace w6cpp_body
