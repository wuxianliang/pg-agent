// spike glue: canonical ABI 手工实现（bytes-in/bytes-out）
// world fiber { export step: func(list<u8>) -> result<list<u8>, string> }
//
// 扁平化 ABI 推导:
//   参数 list<u8> = (ptr i32, len i32)      -> 2 个 i32 参数
//   结果 result<list<u8>, string>:
//     variant(disc i32, payload) ; payload 最大 (ptr,len) 2 个 i32
//     合计 3 个 i32 > MAX_FLAT_RESULTS(1)
//     -> 调用方追加 ret_area 指针参数, callee 写入 12 字节 (disc, ptr, len)
//
// 内存纪律: 静态 arena bump 分配, 不释放。
// 与生产形态一致: r2 是 fresh-instance-per-step, 泄漏无意义。

typedef unsigned int u32;
typedef unsigned char u8;

// ---- 静态 arena: 1 MiB BSS, 不与 malloc/Swift runtime 堆冲突 ----
static u8 arena[16 * 1024 * 1024];
static u32 arena_off = 0;

static u32 arena_alloc(u32 len, u32 align) {
  u32 base = (arena_off + align - 1) & ~(align - 1);
  if (base + len > sizeof(arena)) return 0;
  arena_off = base + len;
  return (u32)&arena[base];
}

// ---- canonical ABI realloc ----
// (old_ptr, old_len, align, new_len) -> ptr
// 简化实现: 总是新分配 + 拷贝旧内容(前缀 min(old,new))。
__attribute__((export_name("cabi_realloc")))
u32 cabi_realloc(u32 old_ptr, u32 old_len, u32 align, u32 new_len) {
  if (new_len == 0) return 0;   // canonical ABI: 仅用于释放, bump 分配器直接泄露
  u32 np = arena_alloc(new_len, align ? align : 1);
  if (!np) return 0;
  if (old_ptr && old_len) {
    u32 n = old_len < new_len ? old_len : new_len;
    u8 *d = (u8 *)np, *s = (u8 *)old_ptr;
    for (u32 i = 0; i < n; i++) d[i] = s[i];
  }
  return np;
}

// ---- Swift 计算核 (Embedded Swift 编译产物中的符号) ----
extern int swift_core_transform(const u8 *in_ptr, int in_len, u8 *out_ptr, int out_cap);

// ---- step 导出 ----
// 核逻辑 spike 语义: 每个字节 +1 变换; 输入为空时报错路径
__attribute__((export_name("step")))
u32 step_export(u32 in_ptr, u32 in_len) {
  u32 *ret = (u32 *)arena_alloc(12, 4);
  if (in_len == 0) {
    static const char msg[] = "empty input";
    u32 mp = arena_alloc(sizeof(msg), 1);
    u8 *d = (u8 *)mp;
    for (u32 i = 0; i < sizeof(msg); i++) d[i] = (u8)msg[i];
    ret[0] = 1;              // disc: error
    ret[1] = mp;
    ret[2] = sizeof(msg) - 1;
    return (u32)ret;
  }
  u32 out = arena_alloc(in_len + 64, 1);
  if (!out) {
    ret[0] = 1; ret[1] = 0; ret[2] = 0;
    return (u32)ret;
  }
  int n = swift_core_transform((const u8 *)in_ptr, (int)in_len, (u8 *)out, (int)in_len + 64);
  if (n < 0) {
    ret[0] = 1; ret[1] = 0; ret[2] = 0;
    return (u32)ret;
  }
  ret[0] = 0;               // disc: ok
  ret[1] = out;
  ret[2] = (u32)n;
  return (u32)ret;
}

// 裸 wasm32 无 libc 环境下 clang 可能生成 memcpy/memset 调用
void *memcpy(void *d, const void *s, __SIZE_TYPE__ n) {
  u8 *dd = (u8 *)d; const u8 *ss = (const u8 *)s;
  for (__SIZE_TYPE__ i = 0; i < n; i++) dd[i] = ss[i];
  return d;
}
void *memset(void *d, int c, __SIZE_TYPE__ n) {
  u8 *dd = (u8 *)d;
  for (__SIZE_TYPE__ i = 0; i < n; i++) dd[i] = (u8)c;
  return d;
}

// ---- Embedded Swift runtime 支撑符号 (零 libc 依赖路线) ----
// fresh-instance-per-step 语义下 free 是 no-op: 实例步后即弃, 工作集即内存上界
typedef __SIZE_TYPE__ size_t;
unsigned int __stack_chk_guard = 0x9e3779b9u;
void __stack_chk_fail(void) { __builtin_trap(); }
int posix_memalign(void **memptr, size_t align, size_t size) {
  if (align < 4) align = 4;
  u32 p = arena_alloc((u32)size, (u32)align);
  if (!p) return 12; // ENOMEM
  *(u32 *)memptr = p;
  return 0;
}
void free(void *p) { (void)p; /* no-op by design: 步后实例销毁回收全部 */ }
