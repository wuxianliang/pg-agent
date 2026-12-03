#!/bin/bash
# build-swift-component.sh — Embedded Swift + 手写 C canonical ABI glue → WASM component
#
# 用法:
#   ./build-swift-component.sh [core-swift-file]     (默认 core-reinforced.swift)
#   SWIFTC=/path/to/swiftc ./build-swift-component.sh
#
# 依赖:
#   1. OSS Swift toolchain (./fetch-toolchain.sh 解包, 或 SWIFTC 环境变量指定)
#   2. swift-6.3.2-RELEASE_wasm artifactbundle (swift sdk install, 含 embedded 变体)
#   3. wasm-ld / wasm-tools (brew install lld wasm-tools)
#   4. homebrew llvm clang ( wasm32 target, -ffreestanding )
set -e
cd "$(dirname "$0")"
B=~/Library/org.swift.swiftpm/swift-sdks/swift-6.3.2-RELEASE_wasm.artifactbundle/swift-6.3.2-RELEASE_wasm/wasm32-unknown-wasip1
SWIFTC="${SWIFTC:-/tmp/swift-oss-6.3.2/usr/bin/swiftc}"
CORE="${1:-core-reinforced.swift}"
CLANG=/opt/homebrew/opt/llvm/bin/clang

echo "swiftc: $("$SWIFTC" --version 2>&1 | head -1)"

echo "== compile swift core ($CORE) =="
cp "$CORE" core-active.swift
"$SWIFTC" -target wasm32-unknown-wasip1 \
  -sdk "$B/WASI.sdk" \
  -resource-dir "$B/swift.xctoolchain/usr/lib/swift" \
  -enable-experimental-feature Embedded -wmo -parse-as-library -static-stdlib \
  -O -c core-active.swift -o core-swift.o
ls -la core-swift.o

echo "== compile C glue =="
"$CLANG" --target=wasm32-unknown-unknown -O2 -ffreestanding -nostdlib -c glue.c -o glue.o

echo "== link (无库路线: 运行时符号由 glue.c 自实现) =="
wasm-ld --no-entry --export-memory glue.o core-swift.o -o core-swift-linked.wasm
ls -la core-swift-linked.wasm

echo "== imports audit (必须为 0 —— WASI 结构性全关) =="
n=$(wasm-tools print core-swift-linked.wasm 2>/dev/null | grep -cE '\(import' || true)
echo "imports: $n"
[ "$n" = "0" ] || { echo "FAIL: unexpected imports"; wasm-tools print core-swift-linked.wasm | grep import; exit 1; }

echo "== componentize =="
mkdir -p wit && cp fiber.wit wit/
wasm-tools component embed wit core-swift-linked.wasm -o embedded-swift.wasm
wasm-tools component new embedded-swift.wasm -o component-swift.wasm
ls -la component-swift.wasm
echo "== BUILD OK =="
