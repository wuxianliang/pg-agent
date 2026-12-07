typedef unsigned char u8;
typedef unsigned int u32;

#define FRESHNESS_INITIAL_SENTINEL 0x51c17e57u
#define FRESHNESS_SENTINEL_XOR 0x5a5a5a5au

static volatile u32 freshness_counter;
static volatile u32 freshness_sentinel = FRESHNESS_INITIAL_SENTINEL;

static void freshness_store_le32(u8 *dst, u32 value) {
  dst[0] = (u8)(value & 0xffu);
  dst[1] = (u8)((value >> 8) & 0xffu);
  dst[2] = (u8)((value >> 16) & 0xffu);
  dst[3] = (u8)((value >> 24) & 0xffu);
}

static u32 freshness_next_sentinel(u32 value) {
  return ((value << 5) | (value >> 27)) ^ FRESHNESS_SENTINEL_XOR;
}

static void freshness_mutate(void) {
  u32 next_counter = freshness_counter + 1u;
  freshness_counter = next_counter;
  freshness_sentinel = freshness_next_sentinel(freshness_sentinel);
}

u32 w6_c17_body_run(const u8 *input, u32 input_len, u8 *output) {
  u32 previous_counter = freshness_counter;
  u32 previous_sentinel = freshness_sentinel;
  u8 command = 0;
  u32 i;

  if (input_len == 1u) {
    if (input[0] == 0x6du) {
      command = 1;
    } else if (input[0] == 0x74u) {
      command = 2;
    }
  }

  output[0] = 0x46u;
  output[1] = 0x52u;
  output[2] = 0x53u;
  output[3] = 0x31u;
  freshness_store_le32(output + 4, previous_counter);
  freshness_store_le32(output + 8, previous_sentinel);
  output[12] = command;
  output[13] = 1;
  output[14] = 0;
  output[15] = 0;
  for (i = 0; i < input_len; i++) {
    output[16 + i] = input[i];
  }

  if (command != 0) {
    freshness_mutate();
  }
  if (command == 2) {
    __builtin_trap();
  }
  return 16u + input_len;
}
