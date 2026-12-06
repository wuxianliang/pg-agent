// v26 W6 spike canonical ABI glue: independent C++20 implementation.
typedef unsigned char u8;
typedef unsigned int u32;
typedef __SIZE_TYPE__ size_t;
typedef __UINTPTR_TYPE__ uptr;
typedef u32 u32_unaligned __attribute__((aligned(1), may_alias));

extern "C" void *memcpy(void *dst, const void *src, size_t len);

extern "C" u8 __heap_base;

namespace w6cpp_body {
u32 run(const u8 *input, u32 input_len, u8 *output);
}

namespace w6cpp_glue {

constexpr u32 arena_size = 16u * 1024u * 1024u;
u32 arena_next;
const char empty_input[] = "empty input";

u32 arena_start() {
  return static_cast<u32>(reinterpret_cast<uptr>(&__heap_base));
}

void arena_reset() {
  arena_next = arena_start();
}

u32 allocate(u32 len, u32 align) {
  if (align == 0) {
    align = 1;
  }
  if ((align & (align - 1u)) != 0) {
    __builtin_trap();
  }
  if (len > arena_size) {
    __builtin_trap();
  }
  if (arena_next == 0) {
    arena_reset();
  }
  const u32 mask = align - 1u;
  if (arena_next > 0xffffffffu - mask) {
    __builtin_trap();
  }
  const u32 base = (arena_next + mask) & ~mask;
  const u32 start = arena_start();
  if (base < start) {
    __builtin_trap();
  }
  const u32 offset = base - start;
  if (offset > arena_size - len) {
    __builtin_trap();
  }
  arena_next = base + len;
  return base;
}

void write_le32_at(u32 address, u32 value) {
  u8 *bytes = reinterpret_cast<u8 *>(static_cast<uptr>(address));
  bytes[0] = static_cast<u8>(value & 0xffu);
  bytes[1] = static_cast<u8>((value >> 8) & 0xffu);
  bytes[2] = static_cast<u8>((value >> 16) & 0xffu);
  bytes[3] = static_cast<u8>((value >> 24) & 0xffu);
}

void write_result(u32 ret_ptr, u32 discriminant, u32 payload_ptr, u32 payload_len) {
  write_le32_at(ret_ptr, discriminant);
  write_le32_at(ret_ptr + 4, payload_ptr);
  write_le32_at(ret_ptr + 8, payload_len);
}

} // namespace w6cpp_glue

extern "C" __attribute__((export_name("cm32p2_realloc")))
u32 cm32p2_realloc(u32 old_ptr, u32 old_len, u32 align, u32 new_len) {
  if (new_len == 0) {
    return 0;
  }
  if (align == 0) {
    align = 1;
  }
  if ((align & (align - 1u)) != 0 || new_len > w6cpp_glue::arena_size) {
    __builtin_trap();
  }
  if (old_ptr != 0 && old_len != 0 && (old_ptr & (align - 1u)) == 0) {
    const u32 start = w6cpp_glue::arena_start();
    if (old_ptr >= start && old_len <= w6cpp_glue::arena_size && old_ptr - start <= w6cpp_glue::arena_size - old_len && old_ptr + old_len == w6cpp_glue::arena_next) {
      const u32 offset = old_ptr - start;
      if (new_len > w6cpp_glue::arena_size - offset) {
        __builtin_trap();
      }
      w6cpp_glue::arena_next = old_ptr + new_len;
      return old_ptr;
    }
  }
  const u32 new_ptr = w6cpp_glue::allocate(new_len, align);
  if (old_ptr != 0 && old_len != 0) {
    const u32 copy_len = old_len < new_len ? old_len : new_len;
    memcpy(
        reinterpret_cast<void *>(static_cast<uptr>(new_ptr)),
        reinterpret_cast<const void *>(static_cast<uptr>(old_ptr)),
        copy_len);
  }
  return new_ptr;
}

extern "C" __attribute__((export_name("cm32p2||step")))
u32 w6_cpp20_step_export(u32 in_ptr, u32 in_len) {
  const u32 ret_ptr = w6cpp_glue::allocate(12, 4);
  if (in_len == 0) {
    w6cpp_glue::write_result(
        ret_ptr,
        1,
        static_cast<u32>(reinterpret_cast<uptr>(w6cpp_glue::empty_input)),
        11);
    return ret_ptr;
  }
  const u32 out_len = 16 + in_len;
  const u32 out_ptr = w6cpp_glue::allocate(out_len, 1);
  const u32 produced = w6cpp_body::run(
      reinterpret_cast<const u8 *>(static_cast<uptr>(in_ptr)),
      in_len,
      reinterpret_cast<u8 *>(static_cast<uptr>(out_ptr)));
  if (produced != out_len) {
    __builtin_trap();
  }
  w6cpp_glue::write_result(ret_ptr, 0, out_ptr, out_len);
  return ret_ptr;
}

extern "C" __attribute__((export_name("cm32p2||step_post")))
void w6_cpp20_step_post_export(u32 ret_ptr) {
  (void)ret_ptr;
}

extern "C" __attribute__((export_name("cm32p2_initialize")))
void cm32p2_initialize() {
  w6cpp_glue::arena_reset();
}

extern "C" void *memcpy(void *dst, const void *src, size_t len) {
  u8 *d = static_cast<u8 *>(dst);
  const u8 *s = static_cast<const u8 *>(src);
  while (len >= 4) {
    *reinterpret_cast<u32_unaligned *>(static_cast<void *>(d)) =
        *reinterpret_cast<const u32_unaligned *>(static_cast<const void *>(s));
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

extern "C" void *memmove(void *dst, const void *src, size_t len) {
  volatile u8 *d = static_cast<volatile u8 *>(static_cast<void *>(dst));
  volatile const u8 *s = static_cast<volatile const u8 *>(static_cast<const void *>(src));
  if (reinterpret_cast<uptr>(dst) < reinterpret_cast<uptr>(src)) {
    for (size_t i = 0; i < len; i++) {
      d[i] = s[i];
    }
  } else {
    for (size_t i = len; i != 0; i--) {
      d[i - 1] = s[i - 1];
    }
  }
  return dst;
}

extern "C" void *memset(void *dst, int value, size_t len) {
  volatile u8 *d = static_cast<volatile u8 *>(static_cast<void *>(dst));
  for (size_t i = 0; i < len; i++) {
    d[i] = static_cast<u8>(value);
  }
  return dst;
}

extern "C" int memcmp(const void *lhs, const void *rhs, size_t len) {
  volatile const u8 *a = static_cast<volatile const u8 *>(static_cast<const void *>(lhs));
  volatile const u8 *b = static_cast<volatile const u8 *>(static_cast<const void *>(rhs));
  for (size_t i = 0; i < len; i++) {
    if (a[i] != b[i]) {
      return a[i] < b[i] ? -1 : 1;
    }
  }
  return 0;
}
