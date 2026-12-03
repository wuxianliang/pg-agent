#!/bin/bash
# fetch-toolchain.sh — OSS Swift 6.3.2 toolchain 免 sudo 解包供给脚本
#
# 背景(spike 实证): Xcode 的 Apple fork swiftc 无法读取 swift.org OSS 的
# swiftmodule(序列化格式版本错配),wasm 编译必须用 OSS toolchain。
# .pkg 安装需要 sudo; 本脚本手工解包到用户目录, 并做选择性抽取以控制磁盘占用
# (完整解包 ~5GB, 选择性抽取 ~500MB)。
#
# 产物: $DEST/usr/bin/swiftc (可独立运行, resource 路径按二进制位置相对解析)
#
# 用法: ./fetch-toolchain.sh [dest-dir]   (默认 /tmp/swift-oss-6.3.2)
set -e
DEST="${1:-/tmp/swift-oss-6.3.2}"
WORK="$(mktemp -d /tmp/swift-oss-fetch.XXXXXX)"
PKG_URL="https://download.swift.org/swift-6.3.2-release/xcode/swift-6.3.2-RELEASE/swift-6.3.2-RELEASE-osx.pkg"

echo "== download (1.5GB) =="
curl -L -o "$WORK/swift-oss.pkg" "$PKG_URL"

echo "== xar extract =="
mkdir -p "$WORK/xar" && cd "$WORK/xar"
xar -xf "$WORK/swift-oss.pkg"
rm -f "$WORK/swift-oss.pkg"   # 尽早释放磁盘: 1.5G pkg + 1.4G payload 并存会撑爆小磁盘
INNER=$(echo swift-*-osx-package.pkg)
PAYLOAD="$WORK/xar/$INNER/Payload"

extract() { # extract <cpio-pattern...> — 注意: 父目录必须预建, cpio 选择性解包不自动建目录
  gzip -dc "$PAYLOAD" | cpio -i --quiet "$@" 2>/dev/null || true
}

echo "== selective payload extract =="
mkdir -p "$DEST" && cd "$DEST"
mkdir -p usr/bin usr/lib/swift/host/compiler usr/lib/swift/host usr/lib/swift/macosx
extract './usr/bin/*'
extract './usr/lib/swift/host/compiler/*'
extract './usr/lib/swift/host/*.dylib'
mkdir -p usr/lib/swift/host/plugins
extract './usr/lib/swift/host/plugins/*'
extract './usr/lib/swift/macosx/lib*.dylib'

# cpio 对部分符号链接解出不完整, 手动补齐
ln -sf swift-frontend usr/bin/swiftc
ln -sf swift-frontend usr/bin/swiftc-legacy-driver

rm -rf "$WORK"
echo "== verify =="
"$DEST/usr/bin/swiftc" --version | head -1
echo "toolchain ready at $DEST/usr/bin/swiftc"
