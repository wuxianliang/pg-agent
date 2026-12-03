import struct, sys
from wasmtime import Store, Engine, Config
from wasmtime.component import Component, Linker

store = Store(Engine(Config()))
linker = Linker(store.engine)
comp = Component.from_file(store.engine, "component-swift.wasm")
inst = linker.instantiate(store, comp)
step = inst.get_func(store, "step")

inp = b"hello\nworld wide\nx"   # 3 行: len 5,10,1 total=16 max=10
out = step(store, inp)
lines, total, mx = struct.unpack("<III", out[:12])
body = out[12:]
expect_body = bytes((b + 1) % 256 for b in inp)
print(f"lines={lines} (exp 3) total={total} (exp 16) max={mx} (exp 10)")
print(f"body match: {body == expect_body}")
ok = lines == 3 and total == 16 and mx == 10 and body == expect_body
print("REINFORCED PASS" if ok else "FAIL")

# 性能粗测: 实例化+调用循环
import time
N = 200
t0 = time.perf_counter()
for _ in range(N):
    store2 = Store(Engine(Config()))
    linker2 = Linker(store2.engine)
    i2 = linker2.instantiate(store2, comp)
    s2 = i2.get_func(store2, "step")
    s2(store2, inp)
t1 = time.perf_counter()
print(f"fresh-instantiate+call: {(t1-t0)/N*1e6:.0f} us/iter (含 engine 重建, 上界)")
# 复用 engine/store 的纯调用
t0 = time.perf_counter()
for _ in range(N):
    step(store, inp)
t1 = time.perf_counter()
print(f"call-only same instance: {(t1-t0)/N*1e6:.0f} us/iter")
