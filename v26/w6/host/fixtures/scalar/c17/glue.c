/* v26 W6 spike canonical ABI glue: independent C17 implementation. */
typedef unsigned char u8;
typedef unsigned int u32;
typedef __SIZE_TYPE__ size_t;
typedef __UINTPTR_TYPE__ uptr;
typedef u32 u32_unaligned __attribute__((aligned(1), may_alias));

void *memcpy(void *dst, const void *src, size_t len);

#define W6_C17_ARENA_SIZE (16u * 1024u * 1024u)

extern u8 __heap_base;
static u32 w6_c17_arena_next;
static const char w6_c17_empty_input[] = "empty input";

extern u32 w6_c17_body_run(const u8 *input, u32 input_len, u8 *output);

static u32 w6_c17_arena_start(void) {
  return (u32)(uptr)&__heap_base;
}

static void w6_c17_arena_reset(void) {
  w6_c17_arena_next = w6_c17_arena_start();
}

static u32 w6_c17_arena_alloc(u32 len, u32 align) {
  u32 mask;
  u32 base;
  u32 start;
  u32 offset;
  if (align == 0) {
    align = 1;
  }
  if ((align & (align - 1u)) != 0) {
    __builtin_trap();
  }
  if (len > W6_C17_ARENA_SIZE) {
    __builtin_trap();
  }
  if (w6_c17_arena_next == 0) {
    w6_c17_arena_reset();
  }
  mask = align - 1u;
  if (w6_c17_arena_next > 0xffffffffu - mask) {
    __builtin_trap();
  }
  base = (w6_c17_arena_next + mask) & ~mask;
  start = w6_c17_arena_start();
  if (base < start) {
    __builtin_trap();
  }
  offset = base - start;
  if (offset > W6_C17_ARENA_SIZE - len) {
    __builtin_trap();
  }
  w6_c17_arena_next = base + len;
  return base;
}

__attribute__((export_name("cm32p2_realloc")))
u32 cm32p2_realloc(u32 old_ptr, u32 old_len, u32 align, u32 new_len) {
  u32 new_ptr;
  u32 copy_len;
  if (new_len == 0) {
    return 0;
  }
  if (align == 0) {
    align = 1;
  }
  if ((align & (align - 1u)) != 0 || new_len > W6_C17_ARENA_SIZE) {
    __builtin_trap();
  }
  if (old_ptr != 0 && old_len != 0 && (old_ptr & (align - 1u)) == 0) {
    u32 start = w6_c17_arena_start();
    if (old_ptr >= start && old_len <= W6_C17_ARENA_SIZE && old_ptr - start <= W6_C17_ARENA_SIZE - old_len && old_ptr + old_len == w6_c17_arena_next) {
      u32 offset = old_ptr - start;
      if (new_len > W6_C17_ARENA_SIZE - offset) {
        __builtin_trap();
      }
      w6_c17_arena_next = old_ptr + new_len;
      return old_ptr;
    }
  }
  new_ptr = w6_c17_arena_alloc(new_len, align);
  if (old_ptr != 0 && old_len != 0) {
    copy_len = old_len < new_len ? old_len : new_len;
    memcpy((void *)(uptr)new_ptr, (const void *)(uptr)old_ptr, copy_len);
  }
  return new_ptr;
}

static void w6_c17_write_result(u32 ret_ptr, u32 discriminant, u32 payload_ptr, u32 payload_len) {
  u32 *ret = (u32 *)(uptr)ret_ptr;
  ret[0] = discriminant;
  ret[1] = payload_ptr;
  ret[2] = payload_len;
}

__attribute__((export_name("cm32p2||step")))
u32 w6_c17_step_export(u32 in_ptr, u32 in_len) {
  u32 ret_ptr = w6_c17_arena_alloc(12, 4);
  u32 out_len;
  u32 out_ptr;
  u32 produced;
  if (in_len == 0) {
    w6_c17_write_result(ret_ptr, 1, (u32)(uptr)w6_c17_empty_input, (u32)sizeof(w6_c17_empty_input) - 1u);
    return ret_ptr;
  }
  out_len = 16 + in_len;
  out_ptr = w6_c17_arena_alloc(out_len, 1);
  produced = w6_c17_body_run((const u8 *)(uptr)in_ptr, in_len, (u8 *)(uptr)out_ptr);
  if (produced != out_len) {
    __builtin_trap();
  }
  w6_c17_write_result(ret_ptr, 0, out_ptr, out_len);
  return ret_ptr;
}

__attribute__((export_name("cm32p2||step_post")))
void w6_c17_step_post_export(u32 ret_ptr) {
  (void)ret_ptr;
}

__attribute__((export_name("cm32p2_initialize")))
void cm32p2_initialize(void) {
  w6_c17_arena_reset();
}

void *memcpy(void *dst, const void *src, size_t len) {
  u8 *d = (u8 *)dst;
  const u8 *s = (const u8 *)src;
  while (len >= 4) {
    *(u32_unaligned *)(void *)d = *(const u32_unaligned *)(const void *)s;
    d += 4;
    s += 4;
    len -= 4;
  }
  while (len != 0) {
    *d++ = *s++;
    len--;
  }
  return dst;
}

void *memmove(void *dst, const void *src, size_t len) {
  volatile u8 *d = (volatile u8 *)dst;
  volatile const u8 *s = (volatile const u8 *)src;
  size_t i;
  if ((uptr)dst < (uptr)src) {
    for (i = 0; i < len; i++) {
      d[i] = s[i];
    }
  } else {
    for (i = len; i != 0; i--) {
      d[i - 1] = s[i - 1];
    }
  }
  return dst;
}

void *memset(void *dst, int value, size_t len) {
  volatile u8 *d = (volatile u8 *)dst;
  size_t i;
  for (i = 0; i < len; i++) {
    d[i] = (u8)value;
  }
  return dst;
}

int memcmp(const void *lhs, const void *rhs, size_t len) {
  volatile const u8 *a = (volatile const u8 *)lhs;
  volatile const u8 *b = (volatile const u8 *)rhs;
  size_t i;
  for (i = 0; i < len; i++) {
    if (a[i] != b[i]) {
      return a[i] < b[i] ? -1 : 1;
    }
  }
  return 0;
}
