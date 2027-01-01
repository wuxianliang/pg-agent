#!/usr/bin/env python3
"""K0.4 embedded-Wasmtime gate. Never downloads or uses a Wasmtime CLI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import tomllib

import frame_cases as fc

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = ROOT / "v30/contracts"
MANIFEST = CONTRACT / "manifest.toml"
THIS = Path(__file__).resolve()
DRIVER = THIS.with_name("engine_driver.rs")
CORE = THIS.parent / "fixtures/engine-core.wat.in"
RUNNER = ROOT / "v30/runner/lib.rs"
FRAME = RUNNER.with_name("frame.rs")
LOCK = CONTRACT / "runner/engine.lock.json"
PROFILE = LOCK.with_name("profile.json")
PROVISIONAL = dict(schema="v30-k0-4-host-profile-v1", component_bytes=262144, input_bytes=1048576,
                   state_bytes=65536, output_bytes=65588, fuel=100000000, wall_ms=500,
                   memory_bytes=16777216, memories=1, table_elements=4096, tables=4, instances=8,
                   wasm_stack=524288, thread_stack=2097152)
NOT_RUN = ["k0_6_postgres", "k0_7_source_rebuild", "production_os_containment", "policy_authorization", "async_policy_execution"]


def need(ok, code):
    if not ok:
        raise ValueError(code)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def index_digest(rows):
    return hashlib.sha256(b"".join(k.encode() + b"\0" + bytes.fromhex(v) for k,v in sorted(rows.items()))).hexdigest()


def trusted(p, digest, code):
    need(p.resolve() == p and p.is_file() and sha(p) == digest, code)
    return p


def cmd(args, *, cwd=None, env=None, input=None, limit=120):
    return sp.check_output(args, cwd=cwd, env=env, input=input, timeout=limit, stderr=sp.PIPE)


def resolve_tool(name):
    p=shutil.which(name)
    need(p, f"TOOL_MISSING_{name}")
    return Path(p).resolve()


def read_build_receipt(path, digest, code):
    need(isinstance(digest,str) and len(digest)==64 and set(digest)<=set("0123456789abcdef"),code)
    need(path.resolve()==path and path.is_file() and path.stat().st_size<=65536,code)
    data=path.read_bytes()
    need(hashlib.sha256(data).hexdigest()==digest,code)
    def no_duplicates(pairs):
        value={}
        for key,item in pairs:
            need(key not in value,code)
            value[key]=item
        return value
    try:
        doc=json.loads(data,object_pairs_hook=no_duplicates)
    except (ValueError,UnicodeError):
        raise ValueError(code) from None
    need(isinstance(doc,dict) and json.dumps(doc,sort_keys=True,separators=(",",":")).encode()+b"\n"==data,code)
    return doc


def admit_delivery(lock, delivery, *, current_sha256=None, historical_receipt=None, manifest=MANIFEST, root=ROOT):
    """The caller must own the cold build and supply its successful stdout digest.

    This compares attestations and exact artifacts; it does not infer execution
    lineage from a pathname or receipt bytes. The historical receipt is evidence
    only: neither it nor its companion binaries are copied into a fresh round.
    """
    need(set(lock["artifact_sha256"])=={"direct","review"},"POLICY_SET")
    need(delivery.resolve()==delivery and delivery.is_dir(),"DELIVERY_PATH")
    receipt=delivery/"build.json"
    if current_sha256 is None:
        need(historical_receipt is None,"CURRENT_RECEIPT_ARGUMENTS")
        trusted(receipt,lock["artifact_report_sha256"],"ARTIFACT_PROVENANCE")
        return {mode:trusted(delivery/(mode+".wasm"),digest,"ARTIFACT_DRIFT") for mode,digest in lock["artifact_sha256"].items()}
    need(historical_receipt is not None and historical_receipt.is_absolute(),"CURRENT_RECEIPT_ARGUMENTS")
    reference=read_build_receipt(historical_receipt,lock["artifact_report_sha256"],"HISTORICAL_RECEIPT_PIN")
    now=read_build_receipt(receipt,current_sha256,"CURRENT_RECEIPT_PIN")
    need(now.get("manifest_sha256")==sha(manifest),"CURRENT_RECEIPT_MANIFEST")
    need(reference.get("schema")=="v30-k0-2-vigoo-build-report-v1" and reference.get("status")=="pass" and
         reference.get("exit_code")==0 and reference.get("blocked")==[],"HISTORICAL_RECEIPT_SHAPE")
    # The audited historical report is the closed semantic baseline. Only the
    # manifest digest may change: all build cells, negative codes, source/tool
    # pins and the exact formal gate identity must still match, byte-for-byte
    # after canonical encoding. No type coercion (0 must not match false).
    need(canonical({k:v for k,v in now.items() if k!="manifest_sha256"})==
         canonical({k:v for k,v in reference.items() if k!="manifest_sha256"}),"CURRENT_RECEIPT_SEMANTICS")
    need(set(p.name for p in delivery.iterdir())=={"build.json","direct.wasm","review.wasm"},"CURRENT_DELIVERY_FILE_SET")
    admitted={mode:trusted(delivery/(mode+".wasm"),digest,"ARTIFACT_DRIFT") for mode,digest in lock["artifact_sha256"].items()}
    # An exact historical baseline is not evidence that the producer inputs on
    # disk are still the same. Recheck the live source/tool identities as well.
    try:
        m=tomllib.loads(manifest.read_text())
        recipe=trusted(root/m["build"]["lock_path"],now["lock_sha256"],"CURRENT_RECEIPT_INPUTS")
        vigoo=tomllib.loads(recipe.read_text())
        need(now["wit_sha256"]==lock["wit_sha256"]==m["wit"]["sha256"],"CURRENT_RECEIPT_INPUTS")
        trusted(root/m["wit"]["path"],now["wit_sha256"],"CURRENT_RECEIPT_INPUTS")
        trusted(root/"v30/tests/k0/test_vigoo_build.py",now["build_gate_sha256"],"CURRENT_RECEIPT_INPUTS")
        need(now["bridge_sha256"]==vigoo["compiler"]["bridge_sha256"] and
             now["std_tree_sha256"]==vigoo["guest"]["std_tree_sha256"],"CURRENT_RECEIPT_INPUTS")
        for tool,digest in now["tools"].items():
            trusted(resolve_tool(tool),digest,"CURRENT_RECEIPT_INPUTS")
        for mode,digest in now["sources"].items():
            trusted(root/vigoo["policies"][mode]["path"],digest,"CURRENT_RECEIPT_INPUTS")
    except (KeyError,OSError,ValueError,TypeError):
        raise ValueError("CURRENT_RECEIPT_INPUTS") from None
    return admitted


def toolchain(lock, args):
    cache=Path.home()/"Library/Caches/pg-agent/v30"
    closure=(args.deps or cache/"wasmtime-inputs"/("wasmtime-52.0.1-"+lock["closure_sha256"][:17])/"deps").absolute()
    need(closure.resolve()==closure and closure.is_dir(), "CLOSURE_MISSING")
    need(all(p.is_file() and not p.is_symlink() and p.suffix in (".rlib",".dylib") for p in closure.iterdir()),"CLOSURE_LAYOUT")
    rows={p.name:sha(p) for p in closure.iterdir()}
    need(len(rows)==lock["closure_count"] and index_digest(rows)==lock["closure_sha256"],"CLOSURE_DRIFT")
    trusted(closure.parent/"origin-Cargo.lock",lock["origin_cargo_lock_sha256"],"ORIGIN_LOCK_DRIFT")
    externs={}
    for alias in ("wasmtime","serde_json","sha2"):
        (name,digest),= [(n,h) for n,h in lock["externs"].items() if n.startswith(f"lib{alias}-")]
        need(rows.get(name)==digest, "EXTERN_DRIFT")
        externs[alias]=closure/name
    if args.rustc is None:
        # Standalone historical path: never let a missing toolchain auto-install.
        rustup=shutil.which("rustup")
        need(rustup is not None,"TOOL_MISSING_rustup")
        env=dict(os.environ,RUSTUP_AUTO_INSTALL="0",CARGO_NET_OFFLINE="true")
        rustc=Path(cmd([rustup,"which","--toolchain",lock["rust_toolchain"],"rustc"],env=env).decode().strip()).resolve()
    else:
        # The offline coordinator already owns an exact executable. Do not
        # rediscover it through a user PATH or a Rustup proxy in the fresh HOME.
        rustc=args.rustc
        need(rustc.is_absolute() and rustc.name=="rustc","RUSTC_PATH")
    trusted(rustc,lock["rustc_sha256"],"RUSTC_DRIFT")
    sysroot=rustc.parent.parent
    entries=[*(sysroot/f"lib/rustlib/{lock['rust_host']}/lib").glob("*"),*sysroot.glob("lib/*.dylib")]
    libs={p.relative_to(sysroot).as_posix():sha(p) for p in entries if p.is_file()}
    need(len(libs)==lock["rust_sysroot_members"] and index_digest(libs)==lock["rust_sysroot_sha256"],"SYSROOT_DRIFT")
    clang=trusted(resolve_tool("clang"),lock["clang_sha256"],"CLANG_DRIFT")
    ld=Path(cmd(["/usr/bin/xcrun","--find","ld"]).decode().strip()).resolve()
    trusted(ld,lock["ld_sha256"],"LINKER_DRIFT")
    need(cmd(["/usr/bin/xcrun","--show-sdk-version"]).decode().strip()==lock["sdk_version"],"SDK_DRIFT")
    sdk=cmd(["/usr/bin/xcrun","--show-sdk-path"]).decode().strip()
    wt=trusted(resolve_tool("wasm-tools"),lock["wasm_tools_sha256"],"WASM_TOOLS_DRIFT")
    if args.current_delivery_sha256 is not None:
        need(args.delivery is not None,"CURRENT_RECEIPT_ARGUMENTS")
    delivery=(args.delivery or cache/"vigoo-inputs"/("k02-delivery-"+lock["artifact_report_sha256"][:16])).absolute()
    policies=admit_delivery(lock,delivery,current_sha256=args.current_delivery_sha256,historical_receipt=args.historical_receipt)
    return rustc, closure, externs, clang, sdk, wt, policies


def stage_build(r, tc, wit, allow_fixture=True):
    rustc, closure, externs, clang, sdk, wt, _=tc
    r.mkdir(); (r/"home").mkdir(); (r/"tmp").mkdir()
    env={"HOME":str(r/"home"),"TMPDIR":str(r/"tmp"),"PATH":"/usr/bin:/bin:/usr/sbin:/sbin",
         "LC_ALL":"C","CARGO_NET_OFFLINE":"true","RUSTUP_AUTO_INSTALL":"0","SDKROOT":sdk,
         "CARGO_MANIFEST_DIR":str(ROOT),"V30_K04_ABI":str(r/"abi.wasm")}
    def wasm(*argv):
        return cmd([wt,*argv], env=env,cwd=r,limit=45)
    def compile(label, *extra):
        a=[rustc,"--edition=2024","-D","warnings","-C",f"linker={clang}","-L",f"dependency={closure}",
           "--remap-path-prefix",f"{ROOT}=pg-agent","--remap-path-prefix",f"{r}=k04-round"]
        a.extend(f"--extern={n}={p}" for n,p in externs.items())
        try: cmd([*a,*extra],cwd=r,env=env,limit=140)
        except sp.CalledProcessError as e:
            with (r/(label+".log")).open("xb") as f: f.write(e.stderr or b"")
            raise ValueError(label+"_BUILD_FAILED") from None
    try:
        wasm("component","embed","--dummy","--world","agent",wit,"-o",r/"abi-core.wasm")
        wasm("component","new",r/"abi-core.wasm","-o",r/"abi.wasm")
    except sp.CalledProcessError as e:
        with (r/"abi.log").open("xb") as f: f.write(e.stderr or b"")
        raise ValueError("REFERENCE_ABI_BUILD") from None
    driver={}
    for mode in ("normal","fixture") if allow_fixture else ("normal",):
        flags=["--cfg","k04_fixtures"] if mode=="fixture" else []
        library=r/f"libk04_host_{mode}.rlib"
        compile(mode+"-lib","--crate-type=rlib","--crate-name=k04_host",*flags,RUNNER,"-o",library)
        driver[mode]=r/f"{mode}-driver"
        compile(mode+"-driver",*flags,f"--extern=k04_host={library}",DRIVER,"-o",driver[mode])
    return driver,wasm,env


def fixtures(r, wasm, wit):
    base=wit.read_text(); template=CORE.read_text(); items={}
    def variant(name,text,world="agent"):
        p=r/f"{name}.wit"; p.write_text(text)
        core=r/f"{name}.core.wasm"; out=r/f"{name}.wasm"
        wasm("component","embed","--dummy","--world",world,p,"-o",core)
        wasm("component","new",core,"-o",out)
        items[name]=out
    variant("extra",base.replace("export policy;","export policy; export unrelated: func();"))
    variant("wrong-version",base.replace("@0.1.0","@0.1.1"))
    variant("abi-drift",base.replace("tokens-left: u64","tokens-left: u32"))
    variant("extra-member",base.replace("decide: func(snapshot:","extra: func(); decide: func(snapshot:"))
    variant("missing","package pgagent:empty; world agent {}\n")
    # Actual outer component import for the WASI CLI exit interface; no host implementation.
    (r/"wasi.wat").write_text('(component (type $exit (instance (type $sig (func (param "status" (result)))) (export "exit" (func (type $sig))))) (import "wasi:cli/exit@0.2.0" (instance (type $exit))))\n')
    items["wasi"]=r/"wasi.wasm"; wasm("parse",r/"wasi.wat","-o",items["wasi"])
    async_wit=r/"async.wit"; async_wit.write_text(base.replace("decide: func(","decide: async func("))
    wasm("component","embed","--dummy-names","legacy","--async-callback","--world","agent",async_wit,"-o",r/"async.core.wasm")
    items["async"]=r/"async.wasm"; wasm("component","new",r/"async.core.wasm","-o",items["async"])
    (r/"shared.wat").write_text('(component (core module (memory 1 2 shared)))\n')
    items["shared"]=r/"shared.wasm"; wasm("parse",r/"shared.wat","-o",items["shared"])
    def callable_(name,body='',start=''):
        src=r/f"{name}.wat"; core=r/f"{name}.core.wasm"; out=r/f"{name}.wasm"
        src.write_text(template.replace('@@BEHAVIOR@@',body).replace('@@START@@',start))
        wasm("component","embed","--world","agent",wit,src,"-o",core)
        wasm("component","new",core,"-o",out)
        items[name]=out
    guarded=lambda body:f"local.get 4 i32.eqz if {body} end"
    callable_("fresh")
    callable_("trap",guarded("unreachable"))
    callable_("fuel",guarded("loop br 0 end"))
    callable_("memory",guarded("i32.const 1024 memory.grow drop"))
    callable_("table",guarded("ref.null func i32.const 8192 table.grow $table drop"))
    callable_("starter",start="(func $fail unreachable) (start $fail)")
    callable_("oversized",guarded("i32.const 40 i32.const 65537 i32.store"))
    callable_("logical-output",guarded("i32.const 40 i32.const 1 i32.store"))
    callable_("echo",guarded("i32.const 8 i64.const -2 i64.store"))
    callable_("offer",guarded("i32.const 32 i32.const 78 i32.store"))
    # Test exact UTF-8 bytes as actually lowered into the guest before returning a selection.
    # The observation's 20-byte layout is tag, ref, summary.ptr, summary.len, truncated.
    callable_("unicode",'''local.get 8 i32.const 1 i32.ne if unreachable end
      local.get 7 i32.load offset=12 i32.const 6 i32.ne if unreachable end
      local.get 7 i32.load offset=8 i32.load i32.const 0xe6adb8e4 i32.ne if unreachable end
      local.get 7 i32.load offset=8 i32.load16_u offset=4 i32.const 0x8796 i32.ne if unreachable end''')
    for name,p in items.items():
        wasm("validate",p)
    return items


def packet(raw, expected):
    return {"op":"frame","frame":raw.hex(), "expected":expected.hex()}


def run_round(r, tc, wit, profile, contract):
    driver,wasm,env=stage_build(r,tc,wit)
    try: bins=fixtures(r,wasm,wit)
    except sp.CalledProcessError as e:
        with (r/"fixtures.log").open("xb") as f: f.write(e.stderr or b"")
        raise ValueError("FIXTURE_BUILD") from None
    timings=r/"timings.jsonl"
    def run(label, artifact, requests=(), overrides=None, mode="fixture", expected=None, invalid_profile=False):
        pf=r/(label+".profile.json")
        data=dict(profile,**(overrides or {}))
        if invalid_profile: del data["wall_ms"]
        with pf.open("xb") as f: f.write(canonical(data)+b"\n")
        payload=b"".join(canonical(row)+b"\n" for row in requests)
        digest=expected or sha(artifact)
        try: stdout=cmd([driver[mode],pf,artifact,digest],input=payload,cwd=r,env=env,limit=45)
        except sp.CalledProcessError as e:
            with (r/(label+".failed.log")).open("xb") as f: f.write(e.stderr or b"")
            raise ValueError(label+"_DRIVER_FAILED") from None
        rows=[json.loads(x) for x in stdout.splitlines()]
        need(rows and type(rows[0].get("admitted")) is bool, label+"_NO_ADMISSION")
        need(len(rows)==(1+len(requests) if rows[0]["admitted"] else 1),label+"_ROW_COUNT")
        with timings.open("ab") as t:
            for i,row in enumerate(rows[1:]):
                if "elapsed_us" in row:
                    t.write(canonical(dict(label=label,i=i,elapsed_us=row.pop("elapsed_us"),fuel=row.get("fuel")))+b"\n")
                    if row["code"]=="WALL_TIMEOUT": row["fuel"]="timing-dependent; see private timing record"
        return rows
    def refused(label,rows,code):
        need(not rows[0]["admitted"] and rows[0]["code"]==code,label+"_PHASE")
        return rows[0]
    static={}
    for name,code in {"wasi":"IMPORTS_FORBIDDEN","extra":"EXPORT_SET","missing":"EXPORT_SET","wrong-version":"EXPORT_SET",
                      "extra-member":"ABI_MISMATCH","abi-drift":"ABI_MISMATCH",
                      "async":"COMPONENT_INVALID","shared":"COMPONENT_INVALID"}.items():
        static[name]=refused(name,run(name,bins[name]),code)
    need(static["wasi"]["surface"]["imports"]==["wasi:cli/exit@0.2.0"],"ACTUAL_WASI_IMPORT")
    direct=tc[-1]["direct"]
    static["digest"]=refused("digest",run("digest",direct,expected="00"*32),"ARTIFACT_DIGEST")
    static["size"]=refused("size",run("size",direct,overrides={"component_bytes":8}),"ARTIFACT_SIZE")
    static["profile"]=refused("profile",run("profile",direct,invalid_profile=True),"PROFILE_INVALID")
    bad=r/"invalid.wasm"; bad.write_bytes(b"\0asm\x0d\0\x01\0\x01\xff")
    static["invalid"]=refused("invalid",run("invalid",bad),"COMPONENT_INVALID")

    expected_path=CONTRACT / "golden/decision/expected.json"
    need(sha(expected_path)==contract["expected"]["sha256"],"DECISION_EXPECTATION_DRIFT")
    expected=json.loads(expected_path.read_bytes())["vectors"]
    source=[]
    for i,item in enumerate(contract["vectors"],1):
        prefix=f"decision-{i:02d}"
        need(item["id"]==prefix and item["path"]==f"v30/contracts/golden/decision/{prefix}.json","DECISION_PATH")
        p=trusted(ROOT/item["path"],item["sha256"],"DECISION_DRIFT")
        source.append(json.loads(p.read_bytes())["input"])
    need(len(source)==len(expected)==16,"DECISION_COUNT")
    actual={}
    for mode,artifact in tc[-1].items():
        rows=run(mode,artifact,[{"op":"fixture","input":s} for s in source]); need(rows[0]["admitted"],f"{mode}_ADMISSION:{rows[0].get('code')}")
        for s,obs,row in zip(source,rows[1:],expected,strict=True):
            ex=row[mode]; label=mode+":"+row["vector_id"]
            need(obs["call_started"],label+"_NOT_CALLED")
            if "fault" in ex:
                need((obs["class"],obs["code"])==("fault",ex["fault"]),label+"_FAULT")
            else:
                need(obs["class"]=="selection",label+"_SELECTION")
                sel=obs["selection"]; needle=ex["selection"]
                offer,= [o for o in s["offers"] if o["id"]==sel["offer_id"]]
                need(offer["operation"]==needle["operation"] and sel["next_state"]==needle["next_state"] and
                     all(sel[k]==v for k,v in s["decision"].items()),label+"_SEMANTICS")
        actual[mode]=rows

    synth={}
    case_types={"trap":("trap","UNREACHABLE",{}),"fuel":("refusal","FUEL_EXHAUSTED",{"fuel":1000}),
                "wall":("refusal","WALL_TIMEOUT",{"fuel":1000000000000,"wall_ms":30}),
                "memory":("refusal","MEMORY_LIMIT",{}),"table":("refusal","TABLE_LIMIT",{}),
                "oversized":("refusal","OUTPUT_LIMIT",{}),"logical-output":("refusal","OUTPUT_LIMIT",{"output_bytes":52}),
                "echo":("refusal","POINT_ECHO_MISMATCH",{}),
                "offer":("refusal","OFFER_NOT_PRESENT",{})}
    def synthetic(steps,summary=""):
        return {"decision":{"point_no":str((1<<64)-1),"revision":"9007199254740993","binding":"00"*32},
                "steps_left":steps,"tokens_left":str((1<<64)-1),"time_left_ms":"1", "state":[],
                "facts":[{"kind":"started","reference":0,"summary":summary,"truncated":False}],
                "offers":[{"id":77,"operation":{"op":"ask","arg":"normal"},"min_steps":0}]}
    for name,(kind,code,overrides) in case_types.items():
        rows=run(name,bins["fuel" if name=="wall" else name],[{"op":"fixture","input":synthetic(s)} for s in (0,1,1)],overrides)
        need(rows[0]["admitted"] and all(x["call_started"] for x in rows[1:]),name+"_NOT_CALLED")
        need((rows[1]["class"],rows[1]["code"])==(kind,code),name+f"_PHASE:{rows[1]}")
        if name=="wall": need(rows[1]["typed_interrupt"] and rows[1]["watchdog_expired"],"NO_ACTUAL_EPOCH_INTERRUPT")
        if name=="fuel": need(not rows[1]["watchdog_expired"],"FUEL_VS_EPOCH")
        need(all(x["class"]=="selection" and x["selection"]["offer_id"]==77 for x in rows[2:]),name+"_FRESH_RECOVERY")
        synth[name]=rows
    rows=run("starter",bins["starter"],[{"op":"fixture","input":synthetic(1)}]); need(rows[0]["admitted"] and rows[1]["class"]=="trap" and not rows[1]["call_started"],"START_PHASE"); synth["starter"]=rows
    rows=run("unicode",bins["unicode"],[{"op":"fixture","input":synthetic(1,"中文")}]*2); need(rows[0]["admitted"] and all(x["class"]=="selection" for x in rows[1:]),"UTF8_GUEST_OR_FRESH_INSTANCE"); synth["unicode"]=rows

    # Derived, independently verified K0.3 cases; opaque pin graph and other digests are fixture-only.
    art=bytes.fromhex(sha(direct)); frames=[]; projections=[]
    for i in range(5):
        f=fc.fixture(i); f[9]=art
        if i==4:  # unchanged byte length (fixed-width digest)
            need(len(fc.ref.seal(f).canonical)==1<<20,"DERIVED_FRAME_BOUNDARY")
        s=fc.ref.seal(f); projections.append(fc.ref.project(fc.ref.verify(s.canonical,s.binding))); frames.append(s)
    raw=frames[0].canonical; binding=frames[0].binding
    wrong=fc.ref.seal(fc.fixture(0))
    proj_requests=[{**packet(s.canonical,s.binding),"op":"project"} for s in frames]
    proj=run("projection",direct,proj_requests); need(proj[0]["admitted"] and [x["projection"] for x in proj[1:]]==projections,"PROJECTION_DRIFT")
    rejects={**fc.raw_cases(), "wrong-policy":(wrong.canonical,"FRAME_ARTIFACT_MISMATCH")}
    batch=[packet(s.canonical,s.binding) for s in frames]+[packet(raw,bytes(32)),packet(raw,b"x")]
    batch += [packet(data,wrong.binding if name=="wrong-policy" else bytes(32)) for name,(data,_) in rejects.items()]
    verified=run("verified",direct,batch,mode="normal")
    need(verified[0]["admitted"] and all(x["class"]=="fault" and x["call_started"] for x in verified[1:6])
         and [x["code"] for x in verified[1:6]] == ["invalid-input"]*4+["no-choice"],"VERIFIED_ADMISSION")
    need([v["code"] for v in verified[6:]]==["BINDING_MISMATCH","BINDING_LENGTH",*[e[-1] for e in rejects.values()]] and all(not v["call_started"] and v["class"]=="refusal" for v in verified[6:]),"VERIFIED_REFUSALS")
    # A successful real policy action fed through normal verified ingress, with full-width identity and a Chinese observation.
    f=fc.fixture(0); f.update({9:art,6:fc.ref.U64,7:9007199254740993,18:(1,fc.ref.U64,1),19:((0,0,"中文",False),),20:((77,(0,0),0),)})
    s=fc.ref.seal(f); success=run("verified-selection",direct,[packet(s.canonical,s.binding)],mode="normal")
    need(success[1]["class"]=="selection" and success[1]["selection"]=={"point_no":str(fc.ref.U64),"revision":"9007199254740993","binding":s.binding.hex(),"offer_id":77,"next_state":[]},"VERIFIED_SELECTION")
    review_artifact=tc[-1]["review"]
    f=fc.fixture(0); f.update({9:bytes.fromhex(sha(review_artifact)),6:fc.ref.U64,7:9007199254740993,
        18:(2,fc.ref.U64,1),19:((3,9,"候选",False),),20:((77,(2,9),0),(fc.ref.U32,(0,2),0))})
    first=fc.ref.seal(f); f[6]-=1; f[21]=bytes([1]); second=fc.ref.seal(f)
    review=run("verified-review",review_artifact,[packet(s.canonical,s.binding) for s in (first,second)],mode="normal")
    need(review[0]["admitted"] and all(x["class"]=="selection" and x["call_started"] for x in review[1:]),"VERIFIED_REVIEW")
    need([(x["selection"]["offer_id"],x["selection"]["next_state"],x["selection"]["binding"]) for x in review[1:]]==
         [(fc.ref.U32,[1],first.binding.hex()),(77,[],second.binding.hex())],"VERIFIED_REVIEW_STATE")
    # No synthetic ingress in the normal driver, even for well-formed fixture packets.
    try: run("normal-fixture-excluded",direct,[{"op":"fixture","input":synthetic(1)}],mode="normal")
    except ValueError as e:
        need(str(e)=="normal-fixture-excluded_DRIVER_FAILED" and (r/"normal-fixture-excluded.failed.log").read_bytes()==b"FIXTURE_COMMAND\n","SYNTHETIC_BOUNDARY")
    else: raise ValueError("SYNTHETIC_ENABLED_IN_NORMAL_DRIVER")
    return {"actual":actual,"static":static,"synthetic":synth,"verified":verified,"verified_selection":success,"verified_review":review,
            "projected":len(projections),"normal_rejects_test_protocol":True,
            "abi_sha256":sha(r/"abi.wasm"), "fixture_sha256":{k:sha(v) for k,v in bins.items()},
            "derived_frame_sha256":[fc.ref.sha256(s.canonical).hexdigest() for s in frames]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deps",type=Path); parser.add_argument("--delivery",type=Path)
    parser.add_argument("--rustc",type=Path,help="Exact rustc executable; skips Rustup discovery but still verifies all pins")
    parser.add_argument("--current-delivery-sha256",help="Digest of successful producer stdout captured by the trusted round coordinator")
    parser.add_argument("--historical-receipt",type=Path,help="Existing exact locked K0.2 build receipt; evidence only")
    parser.add_argument("--output-parent",type=Path); parser.add_argument("--calibrate",action="store_true")
    args=parser.parse_args()
    report={"schema":"v30-k0-4-engine-gate-v1","not_run":NOT_RUN}
    try:
        if args.current_delivery_sha256 is not None or args.historical_receipt is not None:
            need(args.current_delivery_sha256 and args.historical_receipt and args.delivery and not args.calibrate,
                 "CURRENT_RECEIPT_ARGUMENTS")
        lock=json.loads(LOCK.read_bytes()); contract=tomllib.loads(MANIFEST.read_text())
        need(lock["schema"]=="v30-k0-4-engine-lock-v1" and lock["wasmtime_version"]=="52.0.1","ENGINE_LOCK_SCHEMA")
        wit=trusted(ROOT/contract["wit"]["path"],lock["wit_sha256"],"WIT_DRIFT")
        if args.calibrate: profile=PROVISIONAL
        else:
            spec=contract["extensions"]["k0_4_engine"]
            need(spec["schema"]=="v30-k0-4-engine-ref-v1" and ROOT/spec["lock"]==LOCK and ROOT/spec["profile"]==PROFILE,"ENGINE_CONTRACT")
            trusted(LOCK,spec["lock_sha256"],"LOCK_DRIFT"); trusted(PROFILE,spec["profile_sha256"],"PROFILE_DRIFT")
            profile=json.loads(PROFILE.read_bytes()); need(PROFILE.read_bytes()==canonical(profile)+b"\n","PROFILE_CANONICAL")
        tc=toolchain(lock,args)
        os.umask(0o077); out=Path(tempfile.mkdtemp(dir=args.output_parent,prefix="k04-engine-")).resolve()
        print(f"Private retained evidence: {out}",file=__import__('sys').stderr)
        inputs=(MANIFEST,LOCK,wit,RUNNER,FRAME,DRIVER,CORE,THIS,Path(fc.__file__),Path(fc.ref.__file__))
        if not args.calibrate: inputs=(*inputs,PROFILE)
        fingerprints={p.relative_to(ROOT).as_posix():sha(p) for p in inputs}
        rounds=[]; bins=[]
        for name in ("a",) if args.calibrate else ("a","b"):
            r=out/name; row=run_round(r,tc,wit,profile,contract); rounds.append(row)
            with (r/"semantic.json").open("xb") as f: f.write(canonical(row)+b"\n")
            bins.append({name:sha(r/f"{name}-driver") for name in ("normal","fixture")})
        need(all(r==rounds[0] for r in rounds),"SEMANTIC_ROUND_DRIFT")
        need(fingerprints=={p.relative_to(ROOT).as_posix():sha(p) for p in inputs},"SOURCE_DRIFT")
        if args.current_delivery_sha256 is not None:
            # Recheck source files and receipt after execution of both fresh host builds.
            toolchain(lock,args)
            report["delivery_admission"]={"kind":"current_receipt_vs_locked_baseline",
                                           "manifest_sha256":fingerprints[MANIFEST.relative_to(ROOT).as_posix()],
                                           "not_proven":["producer_process_ownership","cold_engine_source_rebuild"],
                                           "current_report_sha256":args.current_delivery_sha256,
                                           "historical_report_sha256":lock["artifact_report_sha256"]}
        report.update(status="calibrated" if args.calibrate else "pass", build_rounds=len(rounds), locks=fingerprints,
                      artifact_sha256=lock["artifact_sha256"], closure_sha256=lock["closure_sha256"],
                      rustc_sha256=lock["rustc_sha256"], embedded_wasmtime=lock["wasmtime_version"], profile=profile,
                      policy_case_count=sum(len(v)-1 for v in rounds[0]["actual"].values()),
                      runner_sha256=bins, semantic_sha256=sha(out/"a/semantic.json"))
    except (ValueError,KeyError,OSError,sp.SubprocessError) as e:
        report.update(status="fail", failure=str(e) if type(e) is ValueError else type(e).__name__)
    print(canonical(report).decode())
    return int(report["status"] not in {"pass","calibrated"})


if __name__=="__main__":
    raise SystemExit(main())
