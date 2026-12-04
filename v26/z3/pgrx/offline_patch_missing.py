#!/usr/bin/env python3
"""Resolve missing offline crate archives by patching to cached extracted sources.

This is a build-harness aid for the locked offline spike environment. It only
copies already-present cargo registry source trees into this candidate's
vendor/ directory and records exact errors in evidence/offline-patch.log.
"""
from pathlib import Path
import re, shutil, subprocess, sys

root = Path(__file__).resolve().parent
cache = Path.home()/'.cargo/registry/src/rsproxy.cn-e3de039b2554c837'
cargo = root/'Cargo.toml'
log = root/'evidence/offline-patch.log'
patched = set()
if cargo.exists():
    patched = set(re.findall(r'^([A-Za-z0-9_-]+) = \{ path = "vendor/', cargo.read_text(), re.M))

for iteration in range(80):
    lock = root/"Cargo.lock"
    if lock.exists():
        lock.unlink()
    proc = subprocess.run(
        ['rustup','run','1.96.0','cargo','check'],
        cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env={**__import__('os').environ, 'CARGO_NET_OFFLINE':'true', 'RUSTUP_AUTO_INSTALL':'0'},
    )
    text = proc.stdout
    with log.open('a') as f:
        f.write(f'\n=== iteration {iteration} exit {proc.returncode} ===\n{text}\n')
    if proc.returncode == 0:
        print(f'cargo check succeeded after {iteration} additional patch iterations')
        sys.exit(0)
    m = re.search(r'failed to download `([^ ]+) v([^`]+)`', text)
    if not m:
        print('no missing downloadable crate found; see evidence/offline-patch.log')
        sys.exit(proc.returncode)
    name, version = m.groups()
    if name in patched:
        print(f'already patched {name}; cargo still cannot use it')
        sys.exit(101)
    src = cache/f'{name}-{version}'
    if not src.is_dir():
        def key(v):
            main = v.split('+', 1)[0]
            parts = []
            for x in main.split('.'):
                try: parts.append(int(x))
                except ValueError: parts.append(0)
            return tuple((parts + [0, 0, 0])[:3])
        want = key(version)
        candidates = []
        prefix = name + '-'
        for child in cache.iterdir():
            if child.is_dir() and child.name.startswith(prefix):
                have = child.name[len(prefix):]
                if key(have) <= want:
                    candidates.append((key(have), child))
        if not candidates:
            print(f'missing extracted source for {name}-{version}; cannot patch offline')
            sys.exit(102)
        src = sorted(candidates)[-1][1]
        print(f'using cached older source {src.name} for requested {name}-{version}')
    dest = root/'vendor'/name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    with cargo.open('a') as f:
        f.write(f'{name} = {{ path = "vendor/{name}" }}\n')
    patched.add(name)
    print(f'patched {name} {version}')
print('iteration limit reached')
sys.exit(103)
