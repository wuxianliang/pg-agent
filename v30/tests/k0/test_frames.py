#!/usr/bin/env python3
"""K0.3 offline cross-language point-frame gate; no probe/runtime dependencies."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import frame_cases as cases
import test_vigoo_build as k02

ref = cases.ref
ROOT = k02.ROOT
KERNEL = ROOT / "v30/kernel/codec/frame.blood"
PACKAGE = KERNEL.with_name("package.blood")
DRIVER = Path(__file__).with_name("frame_driver.blood")
NOT_RUN = ["k0_4_wasmtime", "k0_6_postgres", "k0_7_full_rebuild", "snapshot_producers", "production_crypto_audit"]


def need(ok, label):
    if not ok:
        raise ValueError(label)


def h(b):
    return hashlib.sha256(b).hexdigest()


def rejected(fn, code, name):
    try:
        fn()
    except ref.FrameError as e:
        need(e.code == code, f"{name}:python:{e.code}:{code}")
    else:
        raise ValueError(f"{name}:accepted")


def wire(value):
    """Test observer encoding independent of the product map schema."""
    if type(value) is bool:
        return b"\xf5" if value else b"\xf4"
    if type(value) is int:
        return ref.head(0, value)
    if type(value) is bytes:
        return ref.head(2, len(value)) + value
    if type(value) is str:
        data = value.encode("utf-8")
        return ref.head(3, len(data)) + data
    return ref.head(4, len(value)) + b"".join(map(wire, value))


def observation(p):
    d = p["decision"]
    facts = [(ref.FACTS.index(f["kind"]), f["reference"], f["summary"], f["truncated"]) for f in p["facts"]]
    offers = []
    for o in p["offers"]:
        a = o["operation"]
        op = ref.OPS.index(a["op"])
        pack = [op] if op == 5 else [op, ref.MODES.index(a["arg"]) if op == 0 else a["arg"]]
        offers.append((o["id"], pack, o["min_steps"]))
    return wire([int(d["point_no"]), int(d["revision"]), bytes.fromhex(d["binding"]), p["steps_left"],
                 int(p["tokens_left"]), int(p["time_left_ms"]), facts, offers, bytes(p["state"])])


def verify_cmd(raw, binding):
    return b"\x02" + bytes([len(binding)]) + binding + raw


def exercise(gold, gold_dir, native):
    positive, negative = {}, {}
    need(set(gold["positive"]) == set(cases.NAMES), "GOLDEN_COVERAGE")
    for i, name in enumerate(cases.NAMES):
        expected = gold["positive"][name]
        typed = cases.fixture(i)
        s = ref.seal(typed)
        need((len(s.canonical), h(s.canonical), s.binding.hex()) ==
             (expected["bytes"], expected["sha256"], expected["binding"]), f"{name}:golden")
        if "wire_hex_path" in expected:
            need(expected["wire_hex_path"] == f"{name}.hex", "GOLDEN_PATH")
            path = gold_dir / expected["wire_hex_path"]
            need(path.resolve() == path and path.read_text() == s.canonical.hex()+"\n", f"{name}:golden-bytes")
        verify = ref.verify(s.canonical, s.binding)
        p = ref.project(verify)
        if "projection" in expected:
            need(p == expected["projection"], f"{name}:golden-projection")
        observed = native(bytes([1, i]))
        need(observed == b"S" + s.binding + s.canonical, f"{name}:independent-encode")
        need(ref.project(ref.verify(observed[33:], observed[1:33])) == p, f"{name}:native-to-python")
        need(native(b"\x00" + s.canonical) == observed, f"{name}:native-reencode")
        need(native(verify_cmd(s.canonical, s.binding)) == b"P" + observation(p), f"{name}:native-projection")
        rejected(lambda: ref.project(ref.inspect(s.canonical)), "WRONG_TYPE", name)
        positive[name] = {"bytes": len(s.canonical), "sha256": h(s.canonical), "binding": s.binding.hex(),
                          "independent_encode_equal": True, "bidirectional_decode_equal": True,
                          "native_reencode_equal": True, "verified_projection_equal": True}

    decode_cases = cases.raw_cases()
    need({name: row[1] for name,row in decode_cases.items()} == gold["decode_reject"], "RAW_CASE_COVERAGE")
    for name, (raw, code) in decode_cases.items():
        rejected(lambda: ref.inspect(raw), code, name)
        need(native(b"\x00" + raw) == b"E" + code.encode(), f"{name}:native-decode")
        negative[name] = {"phase": "decode", "python": code, "blood": code}
    typed_rejects = ("state-plus-one", "offers-plus-one", "frame-plus-one", "offer-duplicate")
    need(set(typed_rejects) == gold["encode_reject"].keys(), "TYPED_CASE_COVERAGE")
    for i, name in enumerate(typed_rejects, 5):
        code = gold["encode_reject"][name]
        rejected(lambda: ref.seal(cases.fixture(i)), code, name)
        need(native(bytes([1, i])) == b"E" + code.encode(), f"{name}:native-encode")
        negative[name] = {"phase": "encode", "python": code, "blood": code}
    f = cases.fixture(0)
    f[6] = float(9007199254740993)
    rejected(lambda: ref.seal(f), "WRONG_TYPE", "float-typed")
    negative["float-typed"] = {"phase": "encode", "python": "WRONG_TYPE", "blood": "not_representable_by_u64"}

    known = {b"": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", b"abc": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"}
    for payload, digest in known.items():
        need(h(payload) == digest and native(b"\x03" + payload) == b"H"+bytes.fromhex(digest), "SHA256_KAT")
    base = ref.seal(cases.fixture(1))
    for name, binding, code in (("binding-width", base.binding[:-1], "BINDING_LENGTH"), ("binding-stale", bytes(32), "BINDING_MISMATCH")):
        rejected(lambda: ref.verify(base.canonical, binding), code, name)
        need(native(verify_cmd(base.canonical, binding)) == b"E"+code.encode(), name)
        negative[name] = {"phase": "verify", "python": code, "blood": code}
    changes = {6:1, 7:2, 13:None, 16:0, 18:(0,1,2), 19:(), 20:(), 21:b"changed"}
    changes.update({k:"alternate" for k in range(1,6)})
    changes.update({k:bytes([k+1])*32 for k in (8,9,10,12,14,15,17)})
    for k,v in changes.items():
        f = cases.fixture(1); f[k] = v
        altered = ref.seal(f)
        need(altered.canonical != base.canonical and altered.binding != base.binding, f"field-{k}:binding")
        rejected(lambda: ref.verify(altered.canonical, base.binding), "BINDING_MISMATCH", f"field-{k}")
        need(native(verify_cmd(altered.canonical, base.binding)) == b"EBINDING_MISMATCH", f"field-{k}:native")
    for k in (19,20):
        f = cases.fixture(1); f[k] = tuple(reversed(f[k]))
        altered = ref.seal(f)
        need(altered.binding != base.binding, "ORDER_CHANGES_BINDING")
        need(native(verify_cmd(altered.canonical, base.binding)) == b"EBINDING_MISMATCH", "ORDER_NATIVE")
    for transport in ({"try_no":1,"fence":42,"epoch":7}, {"try_no":2,"fence":43,"epoch":8}):
        # Wrapper fields are not arguments of seal or part of the codec model.
        packet = {**transport, "fields": cases.fixture(1)}
        need(ref.seal(packet["fields"]) == base, "ATTEMPT_WRAPPER_IDENTITY")
    return {"positive":positive, "rejections":negative, "mutated_keys":sorted(changes), "sha256_known_answers":2, "same_point_attempt_wrappers":2}


def commands(stage, lock, bridge, std, cbor, clang, golden, golden_dir):
    home, tmp, ws = (stage / x for x in ("home", "tmp", "workspace"))
    for d in (home, tmp, ws): d.mkdir(parents=True)
    need(not any(home.iterdir()), "HOME_NOT_EMPTY")
    shutil.copytree(std, ws / "std")
    k02.std_matches(ws / "std", lock["guest"]["std_tree_sha256"])
    for rel, data in cbor.items():
        dest = ws / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as out: out.write(data)
    (ws / "kernel").mkdir(); (ws / "driver").mkdir()
    shutil.copyfile(KERNEL, ws / "kernel/frame.blood")
    shutil.copyfile(DRIVER, ws / "driver/main.blood")
    (ws / "workspace.blood").write_text('Workspace { members: ["std", "pkg/cbor", "kernel", "driver"] }\n')
    shutil.copyfile(PACKAGE, ws / "kernel/package.blood")
    (ws / "driver/package.blood").write_text('Package { name: "driver", src: ".", entry: "frame_driver.main", deps: [Dep { name: "kernel" }, Dep { name: "cbor" }] }\n')
    env = {"HOME": str(home), "TMPDIR": str(tmp), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "BLOOD_TOOLCHAIN": "local",
           "BLOOD_OFFLINE": "1", "BLOOD_JOBS": "2", "BLOOD_THREADS": "2", "BLOOD_CC": str(clang), "LC_ALL": "C"}
    binary = stage / "frame-fixtures"
    stages = {}
    for argv in (["check", "kernel", "--offline"], ["lint", "kernel"], ["check", "driver", "--offline"],
                 ["lint", "driver"], ["build", "driver", "--dev", "--offline", "-o", str(binary)]):
        label = "-".join(argv[:2])
        with (stage / (label + ".log")).open("xb") as out:
            p = subprocess.run([bridge,*argv], cwd=ws, env=env, stdout=out, stderr=subprocess.STDOUT, timeout=300)
        need(p.returncode == 0, label + "_FAILED")
        stages[label] = p.returncode
    need(binary.is_file() and os.access(binary,os.X_OK), "MISSING_NATIVE_BINARY")
    def native(payload):
        p = subprocess.run([binary], cwd=ws, env=env, input=payload, capture_output=True, timeout=30)
        if p.returncode != 0 or p.stderr:
            with (stage / "native-failure.log").open("xb") as f: f.write(p.stderr)
            raise ValueError(f"NATIVE_INFRASTRUCTURE:{p.returncode}")
        return p.stdout
    return {"build": stages, "home_initially_empty":True, "matrix":exercise(golden,golden_dir,native)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit",type=Path)
    parser.add_argument("--source",type=Path)
    parser.add_argument("--output-parent",type=Path)
    args = parser.parse_args()
    report = {"schema":"v30-k0-3-frame-gate-v1", "not_run":NOT_RUN, "probe_json_is_product_cbor":False}
    try:
        manifest = k02.read_toml(k02.MANIFEST, "MANIFEST_INVALID")
        lock_path = k02.repo_file(manifest["build"]["lock_path"], "LOCK_MISSING")
        lock = k02.read_toml(lock_path, "LOCK_INVALID"); k02.validate_lock(lock)
        wit = k02.repo_file(manifest["wit"]["path"], "WIT_MISSING")
        k02.check_fingerprint(wit, lock["contract"]["wit_sha256"], "WIT_DRIFT")
        entry = manifest["extensions"]["k0_3_frames"]
        need(entry["schema"] == "v30-k0-3-frame-ref-v1", "FRAME_REF_SCHEMA")
        profile = k02.repo_file(entry["profile"], "FRAME_PROFILE_MISSING")
        vectors = k02.repo_file(entry["vectors"], "FRAME_CORPUS_MISSING")
        k02.check_fingerprint(profile,entry["profile_sha256"],"FRAME_PROFILE_DRIFT")
        k02.check_fingerprint(vectors,entry["vectors_sha256"],"FRAME_CORPUS_DRIFT")
        golden = json.loads(vectors.read_bytes())
        need(golden["schema"] == "v30-k0-3-frame-goldens-v1", "GOLDEN_SCHEMA")
        commit = lock["compiler"]["commit"]
        cache = Path.home() / "Library/Caches/pg-agent/v30"
        kit = args.kit or Path(os.environ.get("V30_BLOOD_KIT", cache / commit))
        default_source = cache / "vigoo-inputs" / f"source-{commit[:8]}-{lock['compiler']['std_commit'][:8]}" / "blood.git"
        src = args.source or Path(os.environ.get("V30_BLOOD_SOURCE", default_source))
        bridge, std = kit.resolve() / "bridge-blood", kit.resolve() / "std"
        k02.check_fingerprint(bridge, lock["compiler"]["bridge_sha256"], "BRIDGE_DRIFT")
        k02.std_matches(std, lock["guest"]["std_tree_sha256"])
        clang = Path(shutil.which("clang") or "/usr/bin/clang")
        k02.check_fingerprint(clang,lock["tools"]["clang_sha256"],"CLANG_DRIFT")
        index = k02.git_object_index(src.resolve(),commit,["pkg/cbor"])
        cbor = {path:k02.source_git(src.resolve(),"show",f"{commit}:{path}") for path in index}
        need(all(h(data)==index[path] for path,data in cbor.items()), "CBOR_TREE_DRIFT")
        os.umask(0o077)
        space = Path(tempfile.mkdtemp(prefix="k03-frame-",dir=args.output_parent)).resolve()
        print(f"Private build evidence retained: {space}",file=sys.stderr)
        source_paths = (KERNEL, PACKAGE, DRIVER, Path(__file__), Path(ref.__file__), Path(cases.__file__))
        inputs = (lock_path, k02.MANIFEST, wit, profile, vectors, *source_paths)
        before = {p:k02.sha(p) for p in inputs}
        a = commands(space/"a",lock,bridge,std,cbor,clang,golden,vectors.parent)
        with (space / "a/semantic.json").open("x") as out:
            json.dump(a,out,sort_keys=True,separators=(",",":"))
        b = commands(space/"b",lock,bridge,std,cbor,clang,golden,vectors.parent)
        with (space / "b/semantic.json").open("x") as out:
            json.dump(b,out,sort_keys=True,separators=(",",":"))
        need((space / "a/semantic.json").read_bytes() == (space / "b/semantic.json").read_bytes(),"INDEPENDENT_ROUND_DRIFT")
        need(before == {p:k02.sha(p) for p in inputs},"INPUT_CHANGED_DURING_GATE")
        report.update(status="pass", independent_builds=2, source_commit=commit,
                      lock_sha256=h(lock_path.read_bytes()), manifest_sha256=h(k02.MANIFEST.read_bytes()),
                      bridge_sha256=h(bridge.read_bytes()), native_clang_sha256=k02.sha(clang), std_tree_sha256=lock["guest"]["std_tree_sha256"],
                      cbor_tree_sha256=k02.tree_digest(index), profile_sha256=entry["profile_sha256"],
                      golden_sha256=entry["vectors_sha256"], implementation={p.name:before[p] for p in source_paths},
                      **a)
        print(json.dumps(report,sort_keys=True,separators=(",",":")))
        return 0
    except (k02.GateError, ValueError, KeyError, OSError, subprocess.SubprocessError) as e:
        if isinstance(e,(OSError,subprocess.SubprocessError)):
            reason = type(e).__name__  # absolute process paths are retained only in private logs
        elif isinstance(e,k02.GateError):
            reason = e.code
        else:
            reason = str(e) if type(e) is ValueError else type(e).__name__
        report.update(status="fail", failure=reason)
        print(json.dumps(report,sort_keys=True,separators=(",",":")))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
