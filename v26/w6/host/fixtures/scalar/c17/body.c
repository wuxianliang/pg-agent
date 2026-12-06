/* Host-owned scalar reference body for SIMD differential evidence. */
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

u32 w6_c17_body_run(const u8 *input, u32 input_len, u8 *output) {
  u32 newline_count = 0;
  u32 maximum = 0;
  u32 current = 0;
  u32 i;
  u8 *marker = c17_marker_storage();

  if (input_len == 0) {
    return 0;
  }

  for (i = 0; i < 4; i++) {
    output[i] = marker[i];
  }

  for (i = 0; i < input_len; i++) {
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
