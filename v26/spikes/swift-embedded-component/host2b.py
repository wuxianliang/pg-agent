import struct
from wasmtime import Store, Engine, Config
from wasmtime.component import Component, Linker

engine = Engine(Config())
comp = Component.from_file(engine, "component-swift.wasm")

def fresh():
    store = Store(engine)
    linker = Linker(engine)
    inst = linker.instantiate(store, comp)
    return store, inst.get_func(store, "step")

inp = b"hello\nworld wide\nx"
store, step = fresh()
out = step(store, inp)
lines, total, mx = struct.unpack("<III", out[:12])
body = out[12:]
expect_body = bytes((b + 1) % 256 for b in inp)
print(f"lines={lines} total={total} max={mx} bodylen={len(body)} match={body == expect_body}")
print("REINFORCED PASS" if (lines,total,mx)==(3,16,10) and body==expect_body else "FAIL")

# 中文行
inp2 = "第一行\n第二行更长一些\nx".encode("utf-8")
out2 = step(store, inp2)
l2, t2, m2 = struct.unpack("<III", out2[:12])
print(f"utf8: lines={l2} total={t2} max={m2} bodylen={len(out2)-12} inlen={len(inp2)}")

# 大输入 (200KB, 测试 arena/堆容量)
inp3 = (b"0123456789\n" * 20000)
out3 = step(store, inp3)
l3, t3, m3 = struct.unpack("<III", out3[:12])
print(f"big: lines={l3} total={t3} bodylen={len(out3)-12}")

# 性能: fresh instantiate + call
import time
N = 100
t0 = time.perf_counter()
for _ in range(N):
    s, st = fresh()
    st(s, inp)
t1 = time.perf_counter()
print(f"fresh-instantiate+call: {(t1-t0)/N*1e6:.0f} us/iter")
t0 = time.perf_counter()
for _ in range(N):
    step(store, inp)
t1 = time.perf_counter()
print(f"call-only: {(t1-t0)/N*1e6:.0f} us/iter")
