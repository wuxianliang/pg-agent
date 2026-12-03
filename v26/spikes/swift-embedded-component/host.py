import sys
from wasmtime import Store, Config
from wasmtime.component import Component, Linker

def run(component_path):
    from wasmtime import Engine
    cfg = Config()
    store = Store(Engine(cfg))
    linker = Linker(store.engine)
    comp = Component.from_file(store.engine, component_path)
    inst = linker.instantiate(store, comp)
    step = inst.get_func(store, "step")
    if step is None:
        print("FAIL: no step export"); return 1

    # case 1: 普通输入 —— 期望每字节 +1
    inp = b"hello wasm"
    out = step(store, bytes(inp))
    print(f"case1 input={inp!r} -> output type={type(out).__name__}")
    print(f"case1 raw result: {out!r}")
    if isinstance(out, bytes):
        expected = bytes((b + 1) % 256 for b in inp)
        print(f"case1 PASS" if out == expected else f"case1 FAIL expected={expected!r}")
    # case 2: 二进制往返 (0x00/0xff 边界)
    inp2 = bytes([0, 255, 1, 254])
    out2 = step(store, inp2)
    print(f"case2 binary: {out2!r} expected={bytes([1,0,2,255])!r}")
    # case 3: 中文 UTF-8
    inp3 = "中文测试".encode("utf-8")
    out3 = step(store, inp3)
    print(f"case3 utf8 len in={len(inp3)} out_len={len(out3) if isinstance(out3,bytes) else out3!r}")
    # case 4: 空输入 —— 期望 error 分支
    out4 = step(store, b"")
    print(f"case4 empty: {out4!r}")
    return 0

sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else "component-standin.wasm"))
