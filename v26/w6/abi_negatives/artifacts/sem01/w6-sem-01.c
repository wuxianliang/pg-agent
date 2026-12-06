/* Lane C W6-SEM-01 semantic-negative control: ABI-correct, deliberately wrong +2 transform. */
typedef unsigned char u8;
typedef unsigned int u32;
typedef __SIZE_TYPE__ size_t;
typedef __UINTPTR_TYPE__ uptr;
#define ARENA_SIZE (16u * 1024u * 1024u)
extern u8 __heap_base;
static u32 arena_next;
static const char empty_input[] = "empty input";
static u32 arena_start(void) { return (u32)(uptr)&__heap_base; }
static void arena_reset(void) { arena_next = arena_start(); }
static void store_le32(u8 *dst, u32 value) {
  dst[0] = (u8)value; dst[1] = (u8)(value >> 8); dst[2] = (u8)(value >> 16); dst[3] = (u8)(value >> 24);
}
static u32 arena_alloc(u32 len, u32 align) {
  u32 mask, base, start, offset;
  if (align == 0) align = 1;
  if ((align & (align - 1u)) != 0 || len > ARENA_SIZE) __builtin_trap();
  if (arena_next == 0) arena_reset();
  mask = align - 1u;
  if (arena_next > 0xffffffffu - mask) __builtin_trap();
  base = (arena_next + mask) & ~mask;
  start = arena_start();
  if (base < start) __builtin_trap();
  offset = base - start;
  if (offset > ARENA_SIZE - len) __builtin_trap();
  arena_next = base + len;
  return base;
}
__attribute__((export_name("cm32p2_realloc")))
u32 cm32p2_realloc(u32 old_ptr, u32 old_len, u32 align, u32 new_len) {
  u32 new_ptr, copy_len, i;
  u8 *dst, *src;
  if (new_len == 0) return 0;
  new_ptr = arena_alloc(new_len, align);
  if (old_ptr != 0 && old_len != 0) {
    copy_len = old_len < new_len ? old_len : new_len;
    dst = (u8 *)(uptr)new_ptr; src = (u8 *)(uptr)old_ptr;
    for (i = 0; i < copy_len; i++) dst[i] = src[i];
  }
  return new_ptr;
}
static void write_result(u32 ret_ptr, u32 discriminant, u32 payload_ptr, u32 payload_len) {
  u32 *ret = (u32 *)(uptr)ret_ptr;
  ret[0] = discriminant; ret[1] = payload_ptr; ret[2] = payload_len;
}
static u32 sem01_body(const u8 *input, u32 input_len, u8 *output) {
  u32 lines = 0, total = 0, maximum = 0, current = 0, i;
  const u8 marker[4] = {'C', '1', '7', 0};
  if (input_len == 0) return 0;
  for (i = 0; i < 4; i++) output[i] = marker[i];
  for (i = 0; i < input_len; i++) {
    u8 byte = input[i];
    output[16 + i] = (u8)(byte + 2u);  /* deliberate W6-SEM-01 mutation: correct transform is +1 */
    if (byte == 0x0au) {
      lines++; total += current; if (current > maximum) maximum = current; current = 0;
    } else {
      current++;
    }
  }
  if (input[input_len - 1] != 0x0au) {
    lines++; total += current; if (current > maximum) maximum = current;
  }
  store_le32(output + 4, lines); store_le32(output + 8, total); store_le32(output + 12, maximum);
  return 16 + input_len;
}
__attribute__((export_name("cm32p2||step")))
u32 sem01_step(u32 in_ptr, u32 in_len) {
  u32 ret_ptr = arena_alloc(12, 4), out_len, out_ptr, produced;
  if (in_len == 0) {
    write_result(ret_ptr, 1, (u32)(uptr)empty_input, (u32)sizeof(empty_input) - 1u);
    return ret_ptr;
  }
  out_len = 16 + in_len;
  out_ptr = arena_alloc(out_len, 1);
  produced = sem01_body((const u8 *)(uptr)in_ptr, in_len, (u8 *)(uptr)out_ptr);
  if (produced != out_len) __builtin_trap();
  write_result(ret_ptr, 0, out_ptr, out_len);
  return ret_ptr;
}
__attribute__((export_name("cm32p2||step_post")))
void sem01_step_post(u32 ret_ptr) { (void)ret_ptr; }
__attribute__((export_name("cm32p2_initialize")))
void cm32p2_initialize(void) { arena_reset(); }
void *memcpy(void *dst, const void *src, size_t len) {
  volatile u8 *d = (volatile u8 *)dst; volatile const u8 *s = (volatile const u8 *)src; size_t i;
  for (i = 0; i < len; i++) d[i] = s[i];
  return dst;
}
void *memmove(void *dst, const void *src, size_t len) {
  volatile u8 *d = (volatile u8 *)dst; volatile const u8 *s = (volatile const u8 *)src; size_t i;
  if ((uptr)dst < (uptr)src) for (i = 0; i < len; i++) d[i] = s[i];
  else for (i = len; i != 0; i--) d[i - 1] = s[i - 1];
  return dst;
}
void *memset(void *dst, int value, size_t len) {
  volatile u8 *d = (volatile u8 *)dst; size_t i;
  for (i = 0; i < len; i++) d[i] = (u8)value;
  return dst;
}
int memcmp(const void *lhs, const void *rhs, size_t len) {
  volatile const u8 *a = (volatile const u8 *)lhs, *b = (volatile const u8 *)rhs; size_t i;
  for (i = 0; i < len; i++) if (a[i] != b[i]) return a[i] < b[i] ? -1 : 1;
  return 0;
}
