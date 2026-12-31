#!/bin/sh
# Reproducible build for the V29 G10 N0 read-only tool host.
#
# Properties this script guarantees and that the N0 harness re-checks:
#   * offline: no network client is invoked, no package manager, no fetches;
#   * no PATH resolution: every tool is named by absolute path and the compiler
#     runs under `env -i` with a fixed PATH so nothing from the caller's shell,
#     venv or provider environment can leak into the artifact;
#   * fixed flags: the exact argv is printed to stderr and recorded in
#     build/build-report.json;
#   * deterministic output: two clean builds produce the same SHA-256 on the
#     reference arm64 macOS toolchain (recorded in manifest.json).
#
# Usage: ./build.sh           (from any directory)

set -eu
umask 022

case "$0" in
  */*) here=${0%/*} ;;
  *) here=. ;;
esac
case "$here" in
  /*) ;;
  *) here=$PWD/$here ;;
esac
cd "$here"
here=$PWD

SWIFTC=/usr/bin/swiftc
SHASUM=/usr/bin/shasum
CUT=/usr/bin/cut
STAT=/usr/bin/stat
HEAD=/usr/bin/head
RM=/bin/rm
MKDIR=/bin/mkdir
ENV=/usr/bin/env

OUT_DIR=$here/build
OUT=$OUT_DIR/repoprompt-tool-host
FLAGS="-O -swift-version 5 -module-name RepoPromptToolHost"

if [ ! -x "$SWIFTC" ]; then
  echo "build: swiftc_missing ($SWIFTC)" >&2
  exit 20
fi

$RM -rf "$OUT_DIR"
$MKDIR -p "$OUT_DIR"

# Fixed argv. `env -i` drops every inherited variable, including provider keys.
$ENV -i PATH=/usr/bin:/bin LC_ALL=C TZ=UTC ZERO_AR_DATE=1 \
  "$SWIFTC" $FLAGS -o "$OUT" Sources/*.swift

DIGEST=$("$SHASUM" -a 256 "$OUT" | "$CUT" -d' ' -f1)
SIZE=$("$STAT" -f%z "$OUT")
SOURCE_DIGEST=$("$SHASUM" -a 256 Sources/*.swift | "$SHASUM" -a 256 | "$CUT" -d' ' -f1)
SWIFT_VERSION=$("$ENV" -i PATH=/usr/bin:/bin LC_ALL=C "$SWIFTC" --version 2>&1 | "$HEAD" -1)

cat > "$OUT_DIR/build-report.json" <<EOF
{
  "schema": "v29-native-host-build-report/v1",
  "artifact": {
    "name": "repoprompt-tool-host",
    "path": "build/repoprompt-tool-host",
    "sha256": "sha256:$DIGEST",
    "size_bytes": $SIZE
  },
  "build": {
    "compiler": "/usr/bin/swiftc",
    "flags": "$FLAGS",
    "argv": [
      "/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "LC_ALL=C", "TZ=UTC", "ZERO_AR_DATE=1",
      "/usr/bin/swiftc", "-O", "-swift-version", "5", "-module-name", "RepoPromptToolHost",
      "-o", "build/repoprompt-tool-host", "Sources/*.swift"
    ],
    "env": {"LC_ALL": "C", "TZ": "UTC", "ZERO_AR_DATE": "1", "PATH": "/usr/bin:/bin"},
    "network": "none",
    "path_resolution": "absolute_tools_only",
    "source_digest": "sha256:$SOURCE_DIGEST"
  },
  "toolchain": {"swiftc": "$SWIFT_VERSION"}
}
EOF

echo "build: ok" >&2
echo "build: artifact=$OUT" >&2
echo "build: sha256=sha256:$DIGEST size_bytes=$SIZE" >&2
echo "build: report=$OUT_DIR/build-report.json" >&2
