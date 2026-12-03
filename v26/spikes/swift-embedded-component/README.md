# Spike: Embedded Swift + 手写 C canonical ABI glue → WASM Component

日期: 2026-12-03 · 状态: **最小样例可行, 本地已验证** · 关联设计: `docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md` §15.3

> 证据范围：本 README 的数字只代表固定工具链、固定样例和本地 spike harness 的一次观测，证明 zero-import Embedded Swift 路线存在；不构成真实模块迁移覆盖率、生产实例化延迟或跨环境性能承诺。设计文档中的性能判断必须按锁定版本独立复测。

## 裁决问题

r2 的 wasm fiber body 要求插件编译为「实现自定义 WIT world 的 WASI 0.2 component」。
Swift 官方无 component 输出工具链(wasi.dev 列 Planned)。本 spike 验证绕行路线:
**Embedded Swift 编译为 wasm32 object + 手写 C canonical ABI glue + wasm-tools 组件化**,
是否能产出零 WASI import、可被 wasmtime 宿主调用的 component。

**结论: 可行。且复杂度有界——因为 r2 的 host ABI 刻意是 bytes-in/bytes-out。**

## 验证证据链

```
core-reinforced.swift ──swiftc(embedded)──> core-swift.o (15KB)
glue.c ──clang(wasm32 freestanding)──> glue.o
     └────── wasm-ld ──────> core-swift-linked.wasm  (零 import)
     └── wasm-tools component embed/new ──> component-swift.wasm (10KB)
     └── wasmtime (python binding) instantiate + step() 调用
```

测试全绿(host2b.py):

| 验证项 | 结果 |
|---|---|
| 字节变换语义 | `hello\nworld wide\nx` → 行统计 lines=3/total=16/max=10 + 每字节+1 body 精确匹配 |
| Array 堆分配 / 泛型 / 闭包 / split/map/reduce | 全部正常工作(embedded runtime 只需补 4 个符号) |
| UTF-8 中文三行 | lines=3 total=31 max=21, 字节级正确 |
| 大输入 | 20000 行 / 220KB 正确处理 |
| 二进制边界 | 0x00→0x01 / 0xff→0x00 回绕正确 |
| error 分支 | 空输入 → `result::err("empty input")` ABI 正确 |
| WASI import 计数 | **0** —— r2「WASI 结构性全关」达成 |
| fresh instantiate+call | **~102µs/iter**(含 Python 绑定开销; Rust host 更低) |
| 复用实例纯调用（仅作编组成本诊断，非生产语义） | ~62µs/iter(大部分为 canonical ABI 编组开销) |

对照: 在本 spike 的本地观察口径下，process spawn 通常为毫秒级；这只支持「wasm 路径值得继续做性能 gate」，不把一至两个数量级差作为未经复测的设计承诺。

## 关键工程事实

1. **手写 glue 复杂度有界。** `glue.c` 全量 ~180 行, 其中 canonical ABI 承重部分
   (`cabi_realloc` + 扁平化返回区写回) 仅几十行。world 由我方钉死版本, 不追上游演进。
   wasm-tools 的类型校验报错直接给出期望签名(`[I32,I32]→[I32]`), 迭代成本低。
   注意: 多值结果不走「调用方传 ret_area 参数」, 而是 **callee 自分配并返回单 i32 指针**
   (wasm-tools 1.263 实测)。该复杂度结论只覆盖 zero-import 的 bytes-in/bytes-out `step` export；
   P1 的 `invoke/query` host import 需要独立 glue 与宿主重入 spike，不得由本样例外推。

2. **Embedded Swift 纯值类型代码零运行时依赖**; Array/泛型/闭包引入的 undefined
   只有 `posix_memalign` / `free` / `__stack_chk_guard` / `__stack_chk_fail` 四个符号,
   glue.c 自实现(arena bump 分配; `free` 为 no-op)。
   `free` no-op 在 fresh-instance-per-step/per-attempt 语义下是 **设计正确**: 步后实例销毁,
   泄漏无意义; 单步工作集即内存上界。
   **生产化注意**: 长输入或大步内工作集场景需换 memory.grow 分配器或链 wasi-libc malloc
   (dlmalloc 纯 wasm 无 import, 未验证, 低风险)。arena 固定 16MB BSS 是 spike 简化。

3. **版本锁定是硬约束。** Xcode 的 Apple fork swiftc(swiftlang-6.3.2.1.108)
   **无法读取** swift.org OSS SDK 的 swiftmodule(报 "compiled module was created by
   an older version of the compiler")。必须用 OSS toolchain(swift-6.3.2-RELEASE)
   精确匹配 wasm SDK artifactbundle。`fetch-toolchain.sh` 自动化免 sudo 解包。

4. **Embedded Swift 无 Foundation。** 这是对 repoprompt-ce 搬迁覆盖率的真正约束
   (其库代码几乎全 import Foundation)。可搬迁的是去 Foundation 化后的纯计算核。
   tree-sitter/PCRE2 的 C interop 在 wasip1 SDK 中可用(clang modulemap 存在), 未验证。

## 文件清单

| 文件 | 作用 |
|---|---|
| `fiber.wit` | spike world: `export step: func(input: list<u8>) -> result<list<u8>, string>` |
| `glue.c` | 手写 canonical ABI + arena 分配器 + embedded runtime 支撑符号 |
| `core-minimal.swift` | 最小编译探针(纯指针算术, 零分配) |
| `core-reinforced.swift` | 加固核(Array/泛型/闭包/行统计) —— 默认构建输入 |
| `standin.c` | ABI 半链验证用的 C 替身(与 Swift 核同签名, 先行验证 glue 正确性) |
| `build-swift-component.sh` | 一键构建: swiftc+clang+wasm-ld+wasm-tools |
| `fetch-toolchain.sh` | OSS toolchain 免 sudo 选择性解包(完整 5GB → ~500MB) |
| `host.py` / `host2.py` / `host2b.py` | wasmtime python 宿主 harness(演进序, 以 host2b 为准) |
| `component-swift.wasm` | 黄金参照组件(10KB, 可由构建脚本再生) |

## 复现

```bash
# 一次性环境
brew install lld wasm-tools wasmtime
swift sdk install <swift-6.3.2-RELEASE_wasm artifactbundle>   # 见 swift.org wasm 页
./fetch-toolchain.sh                                          # OSS toolchain 解包
python3 -m venv venv && ./venv/bin/pip install wasmtime

# 构建与验证
./build-swift-component.sh               # 产出 component-swift.wasm
./venv/bin/python host2b.py              # 期望 REINFORCED PASS + 性能数字
```

## 未验证 / 后续

- full-swift(非 embedded)wasip1 + reactor adapter 路线: 覆盖 Foundation 依赖代码,
  未验证。WASI import 可用 stub 化使其运行时 trap —— 恰好契合 capability 纪律, 值得探。
- tree-sitter/PCRE2 静态链接进 wasm(纯 C, 低风险) —— codemap/regex 插件前置。
- wit-bindgen C 后端生成 glue 替代手写(类型丰富化后手写的维护成本上升时)。
- 预编译制品(module serialization/`.cwasm`)与实例化路径优化对 fresh-instance 延迟的进一步压缩；**不引入跨步或跨 attempt 的可变实例池**。
